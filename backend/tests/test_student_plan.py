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
