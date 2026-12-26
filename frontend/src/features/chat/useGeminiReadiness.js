import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {parseGeminiNotice} from './geminiNotice.js'

// Shared view for an exact verified client/course/thread/conversation. This
// reader is an informational readiness signal only, not permission to send.
export function useGeminiReadiness({client,scope,discover=false,visible=false,suspended=false}){
  const lifetime=useRef(null),[view,setView]=useState(null),seen=useRef(null),[recheckCycle,setRecheckCycle]=useState(0)
  const current=view?.scope===scope?view:null
  const state=current?.state??null,checking=!!current?.checking,error=!!current?.error,busy=!!current?.busy
  useLayoutEffect(()=>{
    const ctx={scope,controller:new AbortController(),sequence:0,read:null,write:null,revision:-1,vote:null,intent:null,withdrawal:false}
    lifetime.current=ctx
    setView(null);seen.current=null
    return ()=>{ctx.controller.abort();ctx.read?.controller.abort();ctx.write?.controller.abort();if(lifetime.current===ctx)lifetime.current=null}
  },[client,scope])
  useLayoutEffect(()=>{
    function restored(event){
      if(!event.persisted)return
      const ctx=lifetime.current
      if(!ctx)return
      ctx.sequence++;ctx.read?.controller.abort();ctx.read=null
      ctx.write?.controller.abort();ctx.write=null
      seen.current=null;setView(null);setRecheckCycle(value=>value+1)
    }
    globalThis.addEventListener('pageshow',restored)
    return ()=>globalThis.removeEventListener('pageshow',restored)
  },[])
  const alive=(ctx,operation)=>lifetime.current===ctx&&!ctx.controller.signal.aborted&&!operation.controller.signal.aborted&&ctx.sequence===operation.sequence
  function verified(ctx,reply){
    const {withdrawalUnconfirmed,...raw}=reply??{}
    const next=parseGeminiNotice(raw)
    if(next.revision<ctx.revision||next.revision===ctx.revision&&next.accepted!==ctx.vote)throw Error('Stale recipient notice')
    ctx.revision=next.revision;ctx.vote=next.accepted
    if(!next.accepted)ctx.withdrawal=false
    return {...next,...(withdrawalUnconfirmed===true||ctx.withdrawal?{withdrawalUnconfirmed:true}:{})}
  }
  function read(){
    const ctx=lifetime.current
    if(!ctx||ctx.scope!==scope||ctx.controller.signal.aborted||ctx.write)return
    if(ctx.read)return ctx.read.promise
    const controller=new AbortController(),operation={controller,sequence:++ctx.sequence}
    ctx.read=operation
    setView(previous=>({scope,state:previous?.scope===scope?previous.state:null,checking:true,error:false,busy:false}))
    operation.promise=(async()=>{
      try{
        const signal=AbortSignal.any([ctx.controller.signal,controller.signal])
        const reply=await client.geminiPrivacy({signal})
        if(alive(ctx,operation))setView({scope,state:verified(ctx,reply),checking:false,error:false,busy:false})
      }catch{if(alive(ctx,operation))setView(previous=>({scope,state:previous?.scope===scope?previous.state:null,checking:false,error:true,busy:false}))}
      finally{if(ctx.read===operation)ctx.read=null}
    })()
    return operation.promise
  }
  async function change(accepted){
    const ctx=lifetime.current
    if(!ctx||ctx.scope!==scope||ctx.controller.signal.aborted||ctx.write||!state||
       (accepted&&(!state.ready||checking||error||state.withdrawalUnconfirmed))||(!accepted&&!state.accepted))return
    if(!accepted)ctx.withdrawal=true
    ctx.read?.controller.abort();ctx.read=null
    const controller=new AbortController(),operation={controller,sequence:++ctx.sequence}
    ctx.write=operation
    const previous=ctx.intent
    if(!previous||previous.accepted!==accepted||previous.revision!==state.revision)
      ctx.intent={accepted,revision:state.revision,key:crypto.randomUUID()}
    setView({scope,state,checking:false,error:false,busy:true})
    try{
      const signal=AbortSignal.any([ctx.controller.signal,controller.signal])
      const reply=await client.geminiConsent(accepted,{idempotencyKey:ctx.intent.key,expectedRevision:ctx.intent.revision,signal})
      if(alive(ctx,operation)){
        const next=verified(ctx,reply)
        if(accepted&&next.accepted&&!reply.withdrawalUnconfirmed){ctx.withdrawal=false;delete next.withdrawalUnconfirmed}
        ctx.intent=null;setView({scope,state:next,checking:false,error:false,busy:false})
      }
    }catch{
      if(alive(ctx,operation))setView({scope,state:{...state,...(ctx.withdrawal?{withdrawalUnconfirmed:true}:{})},checking:false,error:true,busy:false})
    }finally{if(ctx.write===operation)ctx.write=null}
  }
  useEffect(()=>{
    // A transient assistant status/readback check is not a new scope.
    // Avoid a second discovery read after every completed Auto operation.
    if(suspended)return
    if(!discover){seen.current=null;return}
    const last=seen.current
    seen.current={scope,visible}
    if(last?.scope!==scope||visible&&!last.visible)read()
  },[client,scope,discover,visible,suspended,recheckCycle])
  const ready=state?.ready===true&&!checking&&!error&&!busy&&!state.withdrawalUnconfirmed
  return {state,checking,error,busy,ready,current:ready&&state.accepted,read,change}
}
