"""Local deterministic grading suggestions and bounded worksheet DTO."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from backend.app.services.course_grade_draft import GradeDraft, SaveGradeDraft
from backend.app.services.course_grade_scheme import suggest_grade_scheme


def rows(entries, document="selected"):
    return [{"document_id": document, "chunk_id": f"{document}:{i}",
             "page_or_section": loc, "quote": text}
            for i, (loc, text) in enumerate(entries)]


def table(index, entries):
    return [(f"table:{index},row:{i}", text) for i, text in enumerate(entries, 1)]


BASE = table(1, ["Attestation 1 | 30 points", "Attestation 2 | 30 points",
                 "Final exam | 40 points", "Total | 100 points"])
DETAILS = table(2, ["Period | Activity | Maximum points",
                    "Attestation 1 | Practice 1 | 3",
                    "Attestation 1 | Midterm | 15",
                    "Attestation 1 | Project | 12",
                    "Attestation 1 | Total | 30"])


def draft(groups=None, **kwargs):
    return {"version": 1, "mode": "detailed",
            "groups": groups or [
                {"id": "a1", "label": "Attestation 1", "weight": 30, "mode": "total",
                 "max": 30, "score": 24},
                {"id": "a2", "label": "Attestation 2", "weight": 30, "mode": "total",
                 "max": 30, "score": None},
                {"id": "final", "label": "Final exam", "weight": 40, "mode": "total",
                 "max": 40, "score": 0}],
            "finalGroupId": "final",
            "rounding": {"digits": 2, "mode": "half-up"},
            "scale": [], **kwargs}


def test_detailed_explicit_item_maxima_and_provenance_no_scores():
    result = suggest_grade_scheme(rows(BASE + DETAILS))
    assert result["status"] == "suggested"
    a1, a2, final = result["groups"]
    assert a1["mode"] == "items"
    assert [item["max"] for item in a1["items"]] == ["3", "15", "12"]
    assert a1["max"] == "30"
    assert all(item["score"] is None for item in a1["items"])
    assert a2["mode"] == "total"
    assert final["max"] == "40"
    assert result["finalGroupId"] == "final"
    locators = {locator for locator, _ in BASE + DETAILS}
    assert all(source["locator"] in locators for source in result["sources"])
    GradeDraft.model_validate(draft(result["groups"]))


def test_explicit_percent_weight_is_not_raw_maximum():
    result = suggest_grade_scheme(rows([("page:1",
        "Course grading\nAttendance 7%\nActivity on lessons 33%\n"
        "Quizes and Midterm/endterm 20%\nFinal exam 40%\nTotal 100%")]))
    assert result["status"] == "suggested"
    assert [g["weight"] for g in result["groups"]] == ["7", "33", "20", "40"]
    assert all(g["max"] == "100" and g["mode"] == "total" for g in result["groups"])


@pytest.mark.parametrize("text", [
    "Распределение баллов\nАттестация 1 30%\nАттестация 2 30%\nИтоговый экзамен 40%\nИтого 100%",
    "Бағалау жүйесі\n1 аралық бақылау 30%\n2 аралық бақылау 30%\nҚорытынды емтихан 40%\nБарлығы 100%",
])
def test_multilingual_explicit_stage_weights(text):
    result = suggest_grade_scheme(rows([("page:1", text)]))
    assert result["status"] == "suggested"
    assert [g["id"] for g in result["groups"]] == ["a1", "a2", "final"]


def test_incomplete_itemization_does_not_invent_missing_assignments():
    result = suggest_grade_scheme(rows(BASE + [x for x in DETAILS if "Project" not in x[1]]))
    assert result["status"] == "suggested"
    assert result["groups"][0]["mode"] == "total"
    assert result["groups"][0]["items"] == []


@pytest.mark.parametrize("entries", [
    [("page:1","Course credits 6\nFinal exam date 10 April\nAttendance requirement 70%")],
    table(1, ["Attestation 1 | 30 points", "Attestation 2 | 25 points",
              "Final exam | 40 points", "Total | 100 points"]),
    BASE + table(2, ["Attestation 1 | 20 points", "Attestation 2 | 40 points",
                     "Final exam | 40 points", "Total | 100 points"]),
    BASE + [("page:9","Previous semester grading scheme")],
])
def test_unavailable_ambiguous_or_stale_scheme_remains_manual(entries):
    result = suggest_grade_scheme(rows(entries))
    assert result["status"] == "manual"
    assert result["groups"] == []


def test_never_correlate_two_documents():
    result = suggest_grade_scheme(rows(BASE[:3], "a") + rows(BASE[3:], "b"))
    assert result["status"] == "manual"


def test_null_and_zero_are_distinct():
    value = GradeDraft.model_validate(draft()).model_dump(mode="json")
    assert value["groups"][1]["score"] is None
    assert value["groups"][2]["score"] == "0"
    assert SaveGradeDraft.model_validate({"expectedRevision": 0, "draft": None}).draft is None


@pytest.mark.parametrize("edit", [
    lambda x: x.update(version=True),
    lambda x: x["groups"][0].update(score=31),
    lambda x: x["groups"][0].update(score=True),
    lambda x: x["groups"][0].update(score=""),
    lambda x: x["groups"][0].update(weight=35),
    lambda x: x["groups"][0].update(items=[{"id":"p","label":"practice","max":3,"score":3}]),
    lambda x: x["groups"][0].update(id="constructor"),
    lambda x: x["groups"][0].update(max=10001),
    lambda x: x["groups"][0].update(bonus={"max":0,"earned":0}),
    lambda x: x.update(bonus={"max":101,"earned":1}),
    lambda x: x.update(scale=[{"min":80,"letter":"A","gpa":4}]),
    lambda x: x.update(scale=[{"min":0,"letter":"F"}]),
    lambda x: x.update(owner_key="other"),
])
def test_invalid_or_extra_payload_rejected(edit):
    value = deepcopy(draft())
    edit(value)
    with pytest.raises(ValidationError):
        GradeDraft.model_validate(value)


def test_valid_scale_bonus_and_fractional_mixed_input():
    value = draft(scale=[{"min":"0","letter":"F","gpa":0},
                         {"min":90,"letter":"A","gpa":"4.0"}],
                  bonus={"max":"2,5","earned":None,"cap":"extra"})
    final = GradeDraft.model_validate(value).model_dump(mode="json")
    assert final["bonus"]["max"] == "2.5"
    assert final["bonus"]["earned"] is None


MATRIX = table(1, [
    "Assessment activity (points) | Attestation 1 | Attestation 2 | Final exam | Total",
    "Practice 1 | 3 | 0 | — | 3",
    "Midterm | 15 | - | 0 | 15",
    "Project | 12 | 18 | 0 | 30",
    "Practice 2 | 0 | 12 | 0 | 12",
    "Final exam | 0 | 0 | 40 | 40",
    "Total | 30 | 30 | 40 | 100",
])


def test_five_column_native_points_table_builds_real_per_period_items():
    outcome = suggest_grade_scheme(rows(MATRIX))
    assert outcome["status"] == "suggested"
    a1, a2, final = outcome["groups"]
    assert [(i["label"], i["max"]) for i in a1["items"]] == [
        ("Practice 1", "3"), ("Midterm", "15"), ("Project", "12")]
    assert [(i["label"], i["max"]) for i in a2["items"]] == [
        ("Project", "18"), ("Practice 2", "12")]
    assert final["items"][0]["max"] == "40"
    GradeDraft.model_validate(draft(outcome["groups"]))


@pytest.mark.parametrize("change", [
    lambda e: e.__setitem__(0, (e[0][0], e[0][1].replace(" (points)", ""))),
    lambda e: e.__setitem__(2, (e[2][0], e[2][1].replace("15 | - | 0 | 15", "15 | 0 | 15"))),
    lambda e: e.__setitem__(3, (e[3][0], e[3][1].replace("12 | 18 | 0 | 30", "12 | 17 | 0 | 30"))),
    lambda e: e.__setitem__(6, (e[6][0], e[6][1].replace("30 | 30 | 40 | 100", "29 | 31 | 40 | 100"))),
    lambda e: e.append(("table:1,row:8", "Project | 1 | 0 | 0 | 1")),
])
def test_matrix_ambiguous_units_missing_cells_or_inconsistent_sums_stays_manual(change):
    entries = list(MATRIX)
    change(entries)
    response = suggest_grade_scheme(rows(entries))
    assert response["status"] == "manual"
    assert response["groups"] == []


@pytest.mark.parametrize("notice", [
    "Sample only; the actual assessment has not been decided.",
    "Example marking scheme (not an official assessment plan).",
    "Proposed draft; not approved.",
    "Учебный пример, не является схемой этого курса.",
    "Бағалау мысалы:",
])
def test_disclaimed_example_is_not_current_grade_plan(notice):
    text = notice + "\nGrading scheme\nAttestation 1: 30%\nAttestation 2: 30%\nFinal exam: 40%\nTotal: 100%"
    assert suggest_grade_scheme(rows([("page:1",text)]))["status"] == "manual"


def test_unrelated_pedagogical_example_does_not_disable_current_grade_scheme():
    source = rows([("page:1", "Sample only: map used in class.\nCourse topics include cartography.")]+BASE)
    assert suggest_grade_scheme(source)["status"] == "suggested"


def test_matrix_repeated_labels_and_previous_scheme_not_applied():
    duplicate = list(MATRIX)
    duplicate[2] = (duplicate[2][0], duplicate[2][1].replace("Midterm", "Practice 1"))
    assert suggest_grade_scheme(rows(duplicate))["status"] == "manual"
    assert suggest_grade_scheme(rows([("paragraph:900","Previous semester grading scheme")] + MATRIX))["status"] == "manual"


def test_explicit_two_equal_attestations_formula_no_invented_equal_split():
    source = rows([("paragraph:10","Two attestations are administered; each attestation is worth 30 points. Final exam is worth 40 points.")])
    answer = suggest_grade_scheme(source)
    assert answer["status"] == "suggested"
    assert [g["max"] for g in answer["groups"]] == ["30","30","40"]
    split = rows([("paragraph:10","Both attestations are worth 60 points in total. Final exam is worth 40 points.")])
    assert suggest_grade_scheme(split)["status"] == "manual"
    remote = rows([("page:1","Two attestations are administered; each attestation is worth 30 points."),
                   ("page:4","Final exam is worth 40 points.")])
    assert suggest_grade_scheme(remote)["status"] == "manual"


def test_second_complete_native_rubric_must_not_be_silently_ignored():
    first = table(2, ["Activity | Weight (%)", "Attendance | 10%", "Homework | 15%",
        "Midterm | 10%", "Endterm | 10%", "Project / SIS | 15%",
        "Final exam | 40%", "Total | 100%"])
    second = table(5, ["Activity | Weight (%)", "Attendance | 10%", "Homework | 15%",
        "Midterm | 10%", "Endterm | 15%", "SIS | 10%",
        "Final exam | 40%", "Total | 100%"])
    assert suggest_grade_scheme(rows(first))["status"] == "suggested"
    assert suggest_grade_scheme(rows(first + second))["status"] == "manual"


def test_identical_native_duplicate_is_allowed_but_partial_conflict_abstains():
    first = table(2, ["Activity | Weight (%)", "Homework | 20%", "Midterm | 20%",
                      "Final exam | 60%", "Total | 100%"])
    identical = [(loc.replace("table:2", "table:5"), row) for loc, row in first]
    partial = table(6, ["Activity | Weight (%)", "Homework | 25%", "Midterm | 20%"])
    assert suggest_grade_scheme(rows(first + identical))["status"] == "suggested"
    assert suggest_grade_scheme(rows(first + partial))["status"] == "manual"


def test_hypothetical_assessment_context_abstains():
    text = ("If students were graded as follows (hypothetical):\nGrading scheme\n"
            "Attestation 1: 30%\nAttestation 2: 30%\nFinal exam: 40%\nTotal: 100%")
    assert suggest_grade_scheme(rows([("page:1",text)]))["status"] == "manual"


def test_native_schedule_with_explicit_last_weight_column_vetoes_other_rubric():
    # Invented 18-column activity/week layout, preserving all actual cell
    # positions. The second rubric is a veto, never used to make assignments.
    first = table(2, ["Activity | Weight (%)", "Attendance | 10%", "Homework | 15%",
        "Midterm | 10%", "Endterm | 10%", "Project / SIS | 15%",
        "Final exam | 40%", "Total | 100%"])
    def wide(label, value):
        return " | ".join(["", label] + [""] * 15 + [str(value) + "%"])
    second = table(5, [" | ".join(["No.", "Activity"] + ["Week"] * 15 + ["Total (%)"])] +
        [wide(label, value) for label, value in (
            ("Attendance", 10),("Homework", 15),("Midterm", 10),("Endterm", 15),
            ("SIS", 10),("Final exam", 40),("Total",100))])
    assert suggest_grade_scheme(rows(first + second))["status"] == "manual"
    # A bare number in the final cell is not an explicit unit-scoped conflict.
    no_units = [(loc, text.replace("%", "")) for loc, text in second]
    assert suggest_grade_scheme(rows(first + no_units))["status"] == "suggested"


def test_attestation_formula_and_scoped_table_disagreement_not_first_wins():
    conflicting = table(1, ["Attestation 1 | 20 points", "Attestation 2 | 40 points",
                            "Final exam | 40 points", "Total | 100 points"])
    formula = [("paragraph:1","Two attestations are administered; each attestation is worth 30 points. Final exam is worth 40 points.")]
    assert suggest_grade_scheme(rows(formula + conflicting))["status"] == "manual"
