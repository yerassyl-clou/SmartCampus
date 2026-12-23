"""Pure source-scoped grading on invented DOCX and PDF fixtures."""
from unittest import TestCase

from backend.app.services.syllabus_answers import plan, structured_answer


def _sources(entries, doc="selected"):
    return [
        {"document_id": doc, "chunk_id": f"{doc}:{i}", "page_or_section": locator, "quote": quote}
        for i, (locator, quote) in enumerate(entries)
    ]


_PARAGRAPHS = (
    ("paragraph:110", "Assessment Breakdown"),
    ("paragraph:111", "Labs | 20%"),
    ("paragraph:112", "Project | 35%"),
    ("paragraph:113", "Final exam | 45%"),
    ("paragraph:114", "Total | 100%"),
)
_INLINE = "Assessment: Map exercise 25%; field notebook 35%; final review 40%."
_RIVER = ("page:1", f"Course objective: Read fictional maps.\n{_INLINE}\nSubmission: Bring a sketch.")


class ExplicitGradingBreakdownTest(TestCase):
    def ask(self, sources, locale="ru"):
        question = "Какая разбалловка по дисциплине?" if locale == "ru" else "What is the grade breakdown?"
        requested = plan(question, locale)
        self.assertEqual(requested.fields, ("grading",))
        result = structured_answer(requested, sources, {"ready"})
        for citation in result["citations"]:
            original, = [row for row in sources if row["chunk_id"] == citation["chunk_id"]]
            self.assertEqual(citation["document_id"], original["document_id"])
            self.assertIn(citation["quote"], original["quote"])
        return result

    def test_docx_paragraph_grade_is_grounded_without_table_conversion(self):
        for locale in ("ru", "en"):
            with self.subTest(locale=locale):
                actual = self.ask(_sources(_PARAGRAPHS), locale)
                self.assertEqual(actual["kind"], "grounded")
                self.assertEqual([c["quote"] for c in actual["citations"]],
                                 ["Labs | 20%", "Project | 35%", "Final exam | 45%"])
                self.assertEqual([c["page_or_section"] for c in actual["citations"]],
                                 ["paragraph:111", "paragraph:112", "paragraph:113"])
                for value in ("20%", "35%", "45%"):
                    self.assertIn(value, actual["text"])

    def test_pdf_inline_grade_is_grounded_and_cites_exact_same_page_span(self):
        for locale in ("ru", "en"):
            with self.subTest(locale=locale):
                actual = self.ask(_sources([_RIVER]), locale)
                self.assertEqual(actual["kind"], "grounded")
                self.assertEqual(len(actual["citations"]), 1)
                citation, = actual["citations"]
                self.assertEqual(citation["page_or_section"], "page:1")
                self.assertEqual(citation["quote"], _INLINE.removeprefix("Assessment: ").removesuffix("."))
                for value in ("25%", "35%", "40%"):
                    self.assertIn(value, actual["text"])

    def test_paragraph_sequence_missing_header_or_competing_totals_do_not_combine(self):
        for name, entries in {
            "without title": _PARAGRAPHS[1:],
            "gap": (_PARAGRAPHS[0], _PARAGRAPHS[1], ("paragraph:117", "Project | 35%"), *_PARAGRAPHS[3:]),
            "interruption": (_PARAGRAPHS[0], _PARAGRAPHS[1], ("paragraph:112", "Schedule"), *_PARAGRAPHS[3:]),
            "bad explicit total": (*_PARAGRAPHS[:4], ("paragraph:114", "Total | 90%")),
            "arithmetic": (*_PARAGRAPHS[:3], ("paragraph:113", "Final exam | 46%"), _PARAGRAPHS[4]),
            "bare unit": (*_PARAGRAPHS[:2], ("paragraph:112", "Project | 35 points"), *_PARAGRAPHS[3:]),
            "duplicate category": (*_PARAGRAPHS[:2], ("paragraph:112", "Laboratory work | 35%"), *_PARAGRAPHS[3:]),
            "duplicate heading": (*_PARAGRAPHS, ("paragraph:119", "Assessment Breakdown")),
            "extra row after total": (*_PARAGRAPHS, ("paragraph:115", "Participation | 5%")),
            "wrong category": (*_PARAGRAPHS[:2], ("paragraph:112", "Late penalty | 35%"), *_PARAGRAPHS[3:]),
            "conflicting declaration": (*_PARAGRAPHS, ("paragraph:119", "Assessment: Map exercise 25%; final review 75%.")),
        }.items():
            with self.subTest(name=name):
                result = self.ask(_sources(entries))
                self.assertEqual(result["kind"], "insufficient")
                self.assertEqual(result["citations"], [])

    def test_inline_declines_unrelated_mixed_unknown_and_competing_labels(self):
        for text in (
            _INLINE.replace("Assessment", "Attendance policy"),
            _INLINE.replace("25%", "25 points"),
            _INLINE.replace("25%", "24%"),
            _INLINE.replace("field notebook", "field notebook absence penalty"),
            _INLINE.replace("field notebook", "map exercise"),
            _INLINE.replace("; field", ";; field"),
            _INLINE.replace("; field", ". field"),
            _INLINE + "\nAssessment: Map exercise 24%; final review 75%.",
        ):
            with self.subTest(text=text):
                result = self.ask(_sources([("page:1", text)]))
                self.assertEqual(result["kind"], "insufficient")
                self.assertEqual(result["citations"], [])

    def test_sibling_documents_cannot_supply_rows_or_explicit_total(self):
        result = self.ask(
            _sources(_PARAGRAPHS[:3], doc="selected") + _sources(_PARAGRAPHS[3:], doc="sibling")
        )
        self.assertEqual(result["kind"], "insufficient")
        self.assertEqual(result["citations"], [])

    def test_native_table_path_unchanged(self):
        entries = [
            (f"table:1,row:{index}", quote) for index, (_, quote) in enumerate(_PARAGRAPHS[1:], 1)
        ]
        answer = self.ask(_sources(entries))
        self.assertEqual(answer["kind"], "grounded")
        self.assertEqual([c["page_or_section"] for c in answer["citations"]],
                         ["table:1,row:1", "table:1,row:2", "table:1,row:3"])

    def test_paragraph_and_inline_decline_conflicting_legacy_complete_sets(self):
        def table(index, values):
            return tuple((f"table:{index},row:{i}", f"{label} | {value}%")
                         for i, (label, value) in enumerate(zip(
                             ("Labs", "Project", "Final exam", "Total"), (*values, 100)), 1))

        for entries in (
            (*_PARAGRAPHS, *table(3, (10, 30, 60))),
            (_RIVER, *table(3, (20, 35, 45))),
            (*_PARAGRAPHS, *table(3, (20, 35, 45)), *table(4, (10, 30, 60))),
        ):
            with self.subTest(entries=entries):
                result = self.ask(_sources(entries))
                self.assertEqual(result["kind"], "insufficient")
                self.assertEqual(result["citations"], [])

    def test_equivalent_explicit_and_legacy_complete_sets_remain_grounded(self):
        same_table = (
            ("table:1,row:1", "Lab | 20.0%"),
            ("table:1,row:2", "Project | 35%"),
            ("table:1,row:3", "Final examination | 45%"),
            ("table:1,row:4", "Total | 100%"),
        )
        for locale in ("ru", "en"):
            with self.subTest(locale=locale):
                result = self.ask(_sources([*_PARAGRAPHS, *same_table]), locale)
                self.assertEqual(result["kind"], "grounded")
                self.assertEqual([c["page_or_section"] for c in result["citations"]],
                                 ["table:1,row:1", "table:1,row:2", "table:1,row:3"])

    def test_explicit_obsolete_example_context_is_not_current_grading(self):
        for text in (
            f"Example obsolete grading scheme, not in force:\n{_INLINE}\nActual course grading pending.",
            f"Archived:\n{_INLINE}",
            f"Пример устаревшей системы оценивания:\n{_INLINE}",
            f"{_INLINE}\nPrevious grading scheme is not in force.",
        ):
            with self.subTest(text=text):
                result = self.ask(_sources([("page:1", text)]))
                self.assertEqual(result["kind"], "insufficient")
                self.assertEqual(result["citations"], [])
        for entries in (
            (("paragraph:109", "Example grading scheme:"), *_PARAGRAPHS),
            (*_PARAGRAPHS, ("paragraph:115", "Схема оценивания устарела и не действует.")),
        ):
            with self.subTest(entries=entries):
                result = self.ask(_sources(entries))
                self.assertEqual(result["kind"], "insufficient")
                self.assertEqual(result["citations"], [])

    def test_adjacent_non_grade_example_is_not_a_general_veto(self):
        # Obvious grade-context markers, not any nearby occurrence of example.
        result = self.ask(_sources([("page:1", f"Example map exercise: read a fictional map.\n{_INLINE}")]))
        self.assertEqual(result["kind"], "grounded")
        self.assertEqual(len(result["citations"]), 1)
