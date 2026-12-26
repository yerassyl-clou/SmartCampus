"""Fixed, nonpersonal QA questions admitted to hosted synthetic fixtures."""

SYNTHETIC_CANARY_QUESTIONS = frozenset((
    "Какая разбалловка по дисциплине?", "Когда финальный экзамен?",
    "Расскажи о содержании курса.", "Summarize the entire syllabus.",
    "Какие темы изучаются на каждой неделе?", "Какие дедлайны указаны в силлабусе?",
    "Please summarize this syllabus.", "What is the final exam weight?",
    "What does the final line say about the capstone?",
    "О чём этот курс?", "Какой вес у финального экзамена?",
    "Пәннің мақсаты қандай?", "Қорытынды емтиханның үлесі қанша?",
))

GEMINI_SYNTHETIC_RECIPIENT = 'gemini.flash-lite.v1qa'
GEMINI_SYNTHETIC_QUESTION = ('Please summarize the syllabus: course objective, grading breakdown, '
                             'submission cutoff, and closing deliverable.')
