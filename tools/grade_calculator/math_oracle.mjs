/** Self-contained independent integer oracle, including brute-force inverse. */
import assert from 'node:assert/strict';
import { calculate, requiredFinal, createQuickDraft, applyWhatIf } from '../../frontend/src/features/grades/gradeEngine.mjs';
let seed=20261226; function rand(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n;}
const round=(n,d,mode,dig)=>{ const m=10**dig, x=n*m;return ((mode==='floor'?Math.floor(x/d):mode==='ceil'?Math.ceil(x/d):Math.floor((2*x+d)/(2*d)))/m); };
let inverse=0,totals=0,partials=0;
for(let i=0;i<500;i++){
 const d=createQuickDraft({example:true}), a=1+rand(70),b=1+rand(99-a), weights=[a,b,100-a-b], mx=[2+rand(11),2+rand(11),2+rand(11)], score=mx.map(m=>rand(m+1)), den=mx.reduce((a,b)=>a*b), bp=rand(5), bc=rand(2)?'at-max':'extra';
 d.groups.forEach((g,j)=>{g.weight=weights[j];g.max=mx[j];g.score=score[j];g.bonus={max:4,earned:j===2?null:rand(5),cap:rand(2)?'extra':'at-max'}});
 const fb=rand(5);d.groups[2].bonus.earned=fb;
 const digits=rand(3), mode=['floor','ceil','half-up'][rand(3)],basis=['raw','rounded'][rand(2)];d.rounding={digits,mode,basis};d.bonus={max:4,earned:bp,cap:bc};d.scale=[{min:0,letter:'L',gpa:1},{min:75,letter:'H',gpa:3.4}];
 function nFor(ss){let n=ss.reduce((t,x,j)=>t+(den/mx[j])*weights[j]*(d.groups[j].bonus.cap==='at-max'?Math.min(mx[j],x+d.groups[j].bonus.earned):x+d.groups[j].bonus.earned),bp*den);return bc==='at-max'?Math.min(100*den,n):n;}
 const n=nFor(score), cal=calculate(d);assert(cal.ok&&cal.complete);assert(Math.abs(cal.earned-n/den)<1e-8);assert.equal(cal.displayedFinal,round(n,den,mode,digits));assert.equal(cal.letter,(basis==='raw'?n/den:round(n,den,mode,digits))>=75?'H':'L');totals++;
 d.groups[2].score=null;const start=JSON.stringify(d), ca=calculate(d);
 assert(ca.ok&&!ca.complete);assert.equal(ca.finalPercent,null);assert.equal(ca.gradedWeight,weights[0]+weights[1]);assert(Math.abs(ca.maxPossible-nFor([score[0],score[1],mx[2]])/den)<1e-8);partials++;
 for (let k=0;k<3;k++){
 const goal=rand(136);const meets=x=>{let nn=nFor([score[0],score[1],x]);return basis==='raw'?nn>=goal*den:round(nn,den,mode,digits)>=goal};
 const minimal=Array.from({length:mx[2]+1},(_,j)=>j).find(meets);
 const rt=requiredFinal(d,goal,{places:0});assert.equal(rt.status,minimal===undefined?'unreachable':minimal===0?'met':'needed');if(minimal!==undefined)assert.equal(rt.required,minimal);inverse++;
 }
 const w=applyWhatIf(d,{groups:{final:{score:0}}});assert(calculate(w).complete);assert.equal(start,JSON.stringify(d));
}
console.log('grade-math independent exact-integer oracle / seed=20261226: totals='+totals+', partials='+partials+', final-inverse='+inverse+', what-if='+partials+' PASS');
