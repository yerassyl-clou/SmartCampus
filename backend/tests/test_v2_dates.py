from backend.app.services.deadline_candidates import extract_candidates


def test_dates_require_an_explicit_calendar_day():
    rows=extract_candidates("Brief — November 30, 2026.\nDiscuss in Week 8.\nSkip 2026-02-30.")
    assert [(r["literal"],r["date"]) for r in rows]==[("November 30, 2026","2026-11-30"),("Week 8",None)]


from uuid import uuid4
from backend.tests.test_v2_workspace import workspace, consent, key
from backend.app.routes.v2.application import api
from backend.app.routes.v2.workspace import store


def test_confirmation_creates_one_active_deadline(workspace):
    c,_=workspace
    consent(c)
    course=c.post("courses",json={"name":"Example"},headers=key()).json()["data"]["id"]
    with api.dependency_overrides[store]().connection() as db:
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)",(str(uuid4()),str(uuid4()),course,"section 1","Brief: 2026-11-30.\nDiscuss Week 8."))
    first,second=c.get(f"courses/{course}/candidates").json()["data"]["items"]
    assert c.get("deadlines").json()["data"]["items"]==[]
    h=key(); path="candidates/"+first["id"]+"/confirm"
    assert c.post(path,headers=h).json()["data"]["origin"]=="document"
    assert c.post(path,headers=h).status_code==201
    assert len(c.get("deadlines").json()["data"]["items"])==1
    assert c.post("candidates/"+second["id"]+"/confirm",headers=key()).status_code==422
