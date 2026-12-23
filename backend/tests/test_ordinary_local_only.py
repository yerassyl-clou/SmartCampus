"""Actual ordinary route and local extraction, controlled DB contract; never vendor IO."""
from contextlib import contextmanager
from uuid import UUID,uuid4
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from backend.app.routes.v2 import pg_chat

ACTOR,OTHER,THREAD,COURSE,DOC,CHUNK,ANSWER=[str(uuid4()) for _ in range(7)]
QUOTE='Salinity is the concentration of dissolved salts in water.'
SOURCE=dict(document_id=DOC,chunk_id=CHUNK,page_or_section='paragraph:1',quote=QUOTE,course_id=COURSE)

class DB:
    def __init__(self):
        self.receipts={}; self.turn=[]; self.citations=[]; self.slots=[]; self.starts=[]
        self.documents=[dict(document_id=DOC,title='QA12',ingestion_status='ready')]
        self.uploads=[dict(document_id=DOC,original_filename='QA12.docx')]
        self.sources=[SOURCE]
    def execute(self,sql,args=()):
        if 'SELECT fingerprint,result' in sql:
            self.row=self.receipts.get(args)
        elif 'INSERT INTO smartcampus_private.workspace_requests' in sql:
            actor,key,digest,result=args
            self.receipts[actor,key]=dict(fingerprint=digest,result=json.loads(result)); self.row=None
        elif 'UPDATE smartcampus_private.workspace_requests SET result' in sql:
            result,actor,key=args; self.receipts[actor,key]['result']=json.loads(result); self.row=None
        elif 'start_chat() AS ok' in sql or 'start_syllabus_chat() AS ok' in sql:
            self.starts.append(sql); self.row={'ok':True}
        elif 'api_sweep()' in sql:
            self.row=None
        elif 'SELECT d.id::text AS document_id,d.title,d.ingestion_status' in sql:
            assert args==(ACTOR,COURSE); self.row=self.documents
        elif 'SELECT i.document_id::text,i.original_filename' in sql:
            assert args==(ACTOR,COURSE); self.row=self.uploads
        elif 'AND d.course_id=%s AND d.id=%s ORDER BY x.chunk_index' in sql:
            assert args[:2]==(ACTOR,COURSE); self.row=[{**s,'is_syllabus':True} for s in self.sources if s['document_id']==args[2]]
        elif 'SELECT ingestion_status FROM documents' in sql:
            assert args==(ACTOR,COURSE); self.row=[{'ingestion_status':'ready'}]
        elif 'INSERT INTO messages' in sql:
            assert args[:2]==(ACTOR,UUID(THREAD)); self.turn.append(args)
            self.row={'id':ANSWER} if 'RETURNING' in sql else None
        elif 'INSERT INTO message_citations' in sql:
            self.citations.append(args); self.row=None
        else:
            raise AssertionError(sql)
        return self
    def fetchone(self): return self.row
    def fetchall(self): return self.row
    def __iter__(self): return iter(self.row)


def test_forced_local_ordinary_actual_route_exact_source_same_key_and_legacy_fingerprint(monkeypatch):
    db=DB(); actor=ACTOR
    @contextmanager
    def transaction(identity,**kw):
        assert identity in (ACTOR,OTHER)
        yield db
    def thread(_db,identity,ident):
        if identity!=ACTOR or ident!=UUID(THREAD): raise HTTPException(404,'resource_missing')
        return {'course_id':COURSE,'course_title':'Fixture'}
    def context(_db,cid,q):
        assert cid==COURSE; return [SOURCE]
    def search(_db,ident,*,local):
        assert ident==UUID(THREAD); db.slots.append(local); return True
    def messages(_db,identity,ident,**kw):
        assert identity==ACTOR and ident==UUID(THREAD) and kw['message_id']==ANSWER
        return {'items':[{'id':ANSWER,'role':'assistant','text':db.turn[-1][2],
            'citations':[]}]}
    for name,fn in dict(transaction=transaction,thread=thread,_ordinary_context=context,search_slot=search,
        messages=messages,record=lambda *a:None).items(): monkeypatch.setattr(pg_chat,name,fn)
    def no_provider(*a,**kw): raise AssertionError('external route invoked')
    for name in ('_ordinary_groq_writer','_ordinary_release_pin','_ordinary_recipient_grant','select_answer','admit'):
        monkeypatch.setattr(pg_chat,name,no_provider)
    app=FastAPI(); app.include_router(pg_chat.router)
    @app.middleware('http')
    async def trace(request:Request,call_next):
        request.state.request_id='offline'; return await call_next(request)
    app.dependency_overrides[pg_chat.require_actor]=lambda:actor
    client=TestClient(app); url=f'/threads/{THREAD}/messages'; key=str(uuid4())
    payload={'question':'Salinity?','locale':'en','local_only':True}
    def post(body,key=key,path=url): return client.post(path,json=body,headers={'Idempotency-Key':key})
    r=post(payload); assert r.status_code==200,r.text
    result=r.json()['data']; assert result['id']==ANSWER and QUOTE in result['text']
    assert db.citations[0][2:4]==(DOC,CHUNK) and db.citations[0][5:7]==(0,len(QUOTE))
    assert len(db.turn)==2 and len(db.starts)==1 and db.slots==[True]
    assert 'start_syllabus_chat()' in db.starts[0]
    assert post(payload).json()['data']==result and len(db.turn)==2
    assert post({**payload,'local_only':False}).status_code==409
    assert post({**payload,'local_only':'true'},str(uuid4())).status_code==422
    assert post({**payload,'provider':'groq'},str(uuid4())).status_code==422
    actor=OTHER
    assert post(payload,str(uuid4())).status_code==404 and len(db.turn)==2
    actor=ACTOR
    # Legacy absence and explicit false are intentionally identical, but not true.
    monkeypatch.setattr(pg_chat,'_ordinary_groq_writer',lambda:None)
    old=str(uuid4()); original={'question':'Salinity?','locale':'en'}
    assert post(original,old).status_code==200
    assert post({**original,'local_only':False},old).status_code==200
    assert post({**original,'local_only':True},old).status_code==409
    assert len(db.turn)==4 and len(db.starts)==2
    assert db.slots==[True,False] and 'start_chat()' in db.starts[-1]
    # Two Ready documents, deliberately different content. No exact source
    # means an honest clarification, not a silent answer from the other one.
    second=str(uuid4()); second_chunk=str(uuid4()); second_quote='Salinity concerns a different fixture.'
    db.documents.append(dict(document_id=second,title='QA23.pdf',ingestion_status='ready'))
    db.uploads.append(dict(document_id=second,original_filename='QA23.pdf'))
    db.sources.append({**SOURCE,'document_id':second,'chunk_id':second_chunk,'quote':second_quote})
    monkeypatch.setattr(pg_chat,'_ordinary_groq_writer',no_provider)
    # Valid legacy explicit filename with multiple sources uses the bounded
    # local lane even though this question does not classify as structured.
    before=len(db.citations)
    named=post({'question':'Salinity in QA12.docx?','locale':'en'},str(uuid4()))
    assert named.status_code==200 and QUOTE in named.json()['data']['text']
    assert db.citations[-1][2:4]==(DOC,CHUNK)
    assert db.slots[-1] is True and 'start_syllabus_chat()' in db.starts[-1]
    selected=post({**payload,'local_document_id':second},str(uuid4()))
    assert selected.status_code==200 and second_quote in selected.json()['data']['text']
    assert db.citations[-1][2:4]==(second,second_chunk)
    assert len(db.citations)==before+2
    # Quoted exact display title is accepted with an explicit document cue.
    titled=post({'question':'Salinity in document "QA12"?','locale':'en'},str(uuid4()))
    assert titled.status_code==200 and QUOTE in titled.json()['data']['text']
    assert db.citations[-1][2:4]==(DOC,CHUNK)
    for q,scope in [('Salinity?',{}),('Salinity in Missing.docx?',{}),
        ('Salinity in QA12.docx and QA23.pdf?',{}),('Salinity in QA12.docx?',{'local_document_id':second}),
        ('Salinity?',{'local_document_id':str(uuid4())})]:
        prior=len(db.citations); r=post({**payload,'question':q,**scope},str(uuid4()))
        assert r.status_code==200 and 'Choose one ready course document' in r.json()['data']['text'],r.text
        assert len(db.citations)==prior
        assert db.slots[-1] is True and 'start_syllabus_chat()' in db.starts[-1]
    admissions=len(db.starts)
    for extra in ({'local_document_id':DOC},{'local_only':True,'local_document_id':None}):
        assert post({**original,**extra},str(uuid4())).status_code==422
    assert len(db.starts)==admissions
    # Name duplicates (even non-ready) are ambiguous; no cross-source fallback.
    db.documents.append(dict(document_id=str(uuid4()),title='QA12.docx',ingestion_status='failed'))
    prior=len(db.citations); r=post({'question':'Salinity in QA12.docx?','locale':'en'},str(uuid4()))
    assert r.status_code==200 and 'Choose one ready course document' in r.json()['data']['text']
    assert len(db.citations)==prior

    # Actual observed incident shape (QA12 grading versus QA23). The structured
    # validator receives only the explicitly named source, regardless of order.
    db.documents=db.documents[:2]
    first_lines=['COURSE ASSESSMENT CRITERIA','Labs | 25%','Project | 35%','Final exam | 40%','Total | 100%']
    second_lines=['COURSE ASSESSMENT CRITERIA','Labs | 20%','Project | 35%','Final exam | 45%','Total | 100%']
    db.sources=[{**SOURCE,'document_id':d,'chunk_id':str(uuid4()),'page_or_section':f'table:1,row:{i+1}','quote':line}
        for d,lines in ((second,second_lines),(DOC,first_lines)) for i,line in enumerate(lines)]
    prior=len(db.citations)
    r=post({'question':'Какая разбалловка по дисциплине в QA12.docx?','locale':'ru'},str(uuid4()))
    assert r.status_code==200 and all(n in r.json()['data']['text'] for n in ('25%','35%','40%')),r.text
    assert '20%' not in r.json()['data']['text'] and '45%' not in r.json()['data']['text']
    assert len(db.citations)>prior and all(x[2]==DOC for x in db.citations[prior:])
    assert db.slots[-1] is True and 'start_syllabus_chat()' in db.starts[-1]
    r=post({'question':'Какая разбалловка по дисциплине в QA23.pdf.','locale':'ru'},str(uuid4()))
    assert r.status_code==200 and all(n in r.json()['data']['text'] for n in ('20%','35%','45%')),r.text

    # Independently reproduced suffix collision. Longest exact known alias
    # wins at a true boundary, not the shorter same-course document.
    db.documents[1]['title']='New QA12'; db.uploads[1]['original_filename']='New QA12.docx'
    for question in ('Какая разбалловка в New QA12.docx?',
        'What is the grading breakdown in New QA12.docx?',
        'Какая разбалловка в документе "New QA12.docx"?'):
        prior=len(db.citations); r=post({'question':question,'locale':'ru'},str(uuid4()))
        assert r.status_code==200 and all(n in r.json()['data']['text'] for n in ('20%','35%','45%')),r.text
        assert len(db.citations)>prior and all(x[2]==second for x in db.citations[prior:])
    for question,scope in [('Какая разбалловка в BadNew QA12.docx?',{}),
        ('Какая разбалловка в New QA12.docx?',{'local_document_id':DOC})]:
        prior=len(db.citations); r=post({'question':question,'locale':'ru','local_only':True,**scope},str(uuid4()))
        assert r.status_code==200 and 'Не удалось однозначно' in r.json()['data']['text'],r.text
        assert len(db.citations)==prior
    # Exact short alias is still independently usable.
    prior=len(db.citations); r=post({'question':'Какая разбалловка в QA12.docx?','locale':'ru'},str(uuid4()))
    assert r.status_code==200 and '25%' in r.json()['data']['text']
    assert len(db.citations)>prior and all(x[2]==DOC for x in db.citations[prior:])

    # Unknown multiword names are not a permission to guess a known suffix
    # (with either one or both same-course sources). Explicit cue or quotes
    # establish the requested boundary; no arbitrary preceding word does.
    for question in ('Какая разбалловка в Missing QA12.docx?',
        'What is the grading breakdown in Other New QA12.docx?',
        'Какая разбалловка в "Missing QA12.docx"?'):
        prior=len(db.citations); r=post({'question':question,'locale':'ru'},str(uuid4()))
        assert r.status_code==200 and 'Не удалось однозначно' in r.json()['data']['text'],r.text
        assert len(db.citations)==prior
    db.documents=db.documents[:1]; db.uploads=db.uploads[:1]
    prior=len(db.citations); r=post({'question':'Что в Missing QA12.docx?','locale':'ru'},str(uuid4()))
    assert r.status_code==200 and 'Не удалось однозначно' in r.json()['data']['text'] and len(db.citations)==prior
    for question in ('QA12.docx: What is the grading breakdown?',
        'What is the grading breakdown (QA12.docx)?',
        'Какая разбалловка в QA12.docx?',
        'What is the grading breakdown in QA12.docx?'):
        prior=len(db.citations); r=post({'question':question,'locale':'ru'},str(uuid4()))
        assert r.status_code==200 and '25%' in r.json()['data']['text'],r.text
        assert len(db.citations)>prior and all(x[2]==DOC for x in db.citations[prior:])
