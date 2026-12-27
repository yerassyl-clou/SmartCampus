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
