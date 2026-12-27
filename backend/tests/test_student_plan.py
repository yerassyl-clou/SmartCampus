from backend.app.services.assistant.local_compound import requested_fields


def test_local_student_clauses():
    for query, fields in [
        ("КАКОВЫ  цели дисциплины?!", ("objective",)),
        ("Какие требования по посещаемости?", ("attendance",)),
        ("Қандай тапсырмаларды орындау керек?", ("assignments",)),
        ("What score do I need for an A?", ("scale",)),
        ("Расскажи о курсе и его разбалловке.", ("overview","grading")),
        ("Цель лабораторной работы?", ()),
        ("Attendance policy for MATH 123?", ()),
    ]:
        assert requested_fields(query,"Physics")==fields


def test_policy_and_aims_are_local(monkeypatch):
    from backend.tests.test_local_compound import ask
    rows = (("paragraph:1","SYLLABUS"),("paragraph:2","Discipline: Coastal Physics"),
            ("paragraph:3","GENERAL COURSE AIMS:\nTo measure waves in shallow water."),
            ("paragraph:4","Attendance must be more than 76%"))
    assert "76%" in ask(monkeypatch,"Attendance policy?",rows=rows).result["text"]
    assert "measure waves" in ask(monkeypatch,"Какая цель дисциплины?", "ru",rows).result["text"]
    assert not ask(monkeypatch,"Attendance policy?",rows=rows,title="Biology").result
    assert not ask(monkeypatch,"Attendance policy?",rows=rows+(("paragraph:5","Previous syllabus"),)).result


def test_task_list_is_not_a_lecture_schedule(monkeypatch):
    from backend.tests.test_local_compound import ask
    rows = (("paragraph:1","SYLLABUS"),("paragraph:2","Discipline: Coastal Physics"),
            ("paragraph:3","Week | SIS | Cost (in points)"),("paragraph:4","2 | Tide map | 5"))
    assert "Tide map" in ask(monkeypatch,"Deliverables?",rows=rows).result["text"]
    assert not ask(monkeypatch,"Deliverables?",rows=rows[:2]+(("paragraph:3","Week | Topic | Hours"),rows[3])).result


def test_disjoint_fields_and_missing(monkeypatch):
    from backend.tests.test_local_compound import ask
    rows = (("paragraph:1","SYLLABUS"),("paragraph:2","Discipline: Coastal Physics"),
            ("paragraph:3","GENERAL COURSE AIMS:\nTo measure waves in shallow water."),
            ("paragraph:4","Attendance must be more than 76%"))
    result = ask(monkeypatch,"Course aims and attendance policy?",rows=rows)
    assert set(result.covered)=={"attendance","objective"} and len(result.result["citations"])==2
    partial = ask(monkeypatch,"Course aims and required coursework?",rows=rows)
    assert partial.missing==("assignments",) and partial.covered==("objective",)
