"""Find coherent grade breakdowns, keeping table rows and policy spans."""
from decimal import Decimal
import re

from .syllabus_evidence import Fact, lines

NUMBER = r"\d{1,3}(?:[.,]\d{1,2})?"
WEIGHT = re.compile(
    rf"^([^|\n]{{2,105}}?)(?:\s*\|\s*[»—–-]?\s*|\s+[-–—:]?\s*)"
    rf"({NUMBER})\s*(%|points?|балл\w*)?\s*[.*]?$", re.I)
TOTAL = re.compile(r"^(?:total|overall|итого|всего)\b", re.I)
PERCENT_CONTEXT = re.compile(r"(?:maximums?|scores?|weights?|grading|максимум)[^\n]{0,20}%", re.I)
CATEGORY = re.compile(
    r"exam|assess|quiz|particip|activit|attendance|practice|lab\b|assignment|project|term|"
    r"\bt?sis\b|homework|test|coursework|presentation|essay|report|экзам|работ|посещ|контрол|проект", re.I)
EACH = re.compile(
    r"\b(?:two\s+(?:intermediate\s+)?attestations|(?:intermediate\s+)?attestations\s*"
    r"\(\s*(?:on\s+)?\d{1,2}(?:\s*th|st|nd|rd|[\"”']{1,2})?\s+and\s+"
    r"\d{1,2}(?:\s*th|st|nd|rd|[\"”']{1,2})?\s+weeks?\))"
    rf".{{0,380}}?\beach\s+attestation\s+(?:is|worth|carries)\s+({NUMBER})\s+points?", re.I | re.S)
EXAM = re.compile(
    rf"\bfinal exam(?:ination)?\b.{{0,220}}?(?:maximum\s+number\s+of\s+points\s+is|worth)\s+({NUMBER})\b",
    re.I | re.S)
PRIOR = re.compile(rf"out of ({NUMBER}) cumulative prior (?:to )?(?:the )?final exam(?:ination)?", re.I)
EXAM_TOTAL = re.compile(rf"final exam(?:ination)?[^\n]{{0,135}}?\s+out of ({NUMBER})\b", re.I)
MIDTERM = re.compile(rf"mid[\s-]?term assessment\s*\(({NUMBER}) points? maximum\)", re.I)


def numeric(s):
    return Decimal(s.replace(",", "."))


def category(name, ru):
    name = name.strip(" .*:—-")
    if not ru:
        return name
    normalized = re.sub(r"[-\s./]+", " ", name.lower()).strip()
    labels = {
        "attendance": "Посещение", "attendance participation": "Посещение и участие",
        "attendance and participation": "Посещение и участие",
        "attendance and activity on lessons": "Посещение и активность на занятиях",
        "practice": "Практика", "activity on lessons": "Активность на занятиях",
        "in class activity": "Активность на занятиях", "participation": "Участие",
        "quiz": "Квиз", "quizzes": "Квизы", "midterm endterm": "Midterm/Endterm",
        "final exam": "Итоговый экзамен", "final examination": "Итоговый экзамен",
        "final examination: project": "Итоговый экзамен (проект)",
        "midterm project defense": "Защита проекта Midterm",
        "endterm project defense": "Защита проекта Endterm",
        "mid term test": "Тест Midterm", "end term test": "Тест Endterm",
    }
    if re.fullmatch(r"quiz+es and midterm endterm", normalized):
        return "Квизы и Midterm/Endterm"
    numbered = re.fullmatch(r"(assignment|mid of term test|endterm test|test)(?: mid term)? (\d+)", normalized)
    if numbered:
        return ("Задание " if numbered[1] == "assignment" else "Тест ") + numbered[2]
    return labels.get(normalized, name)


def _vertical(rows, ru):
    pending = []
    context = None
    for index, row in enumerate(rows):
        match = PERCENT_CONTEXT.search(row.text)
        if match:
            context = index, row.excerpt(*match.span())
        pair = WEIGHT.fullmatch(row.text)
        if not pair or not any(ch.isalpha() for ch in pair[1]) or numeric(pair[2]) > 100:
            pending = []
            continue
        label, value, unit = pair.groups()
        if not TOTAL.search(label):
            if not unit and "|" not in row.text:
                pending = []
                continue
            pending.append((row, label, value, unit))
            continue
        if (2 <= len(pending) <= 14 and sum(numeric(item[2]) for item in pending) == numeric(value)
                and any(CATEGORY.search(item[1]) for item in pending)):
            if unit == "%" or any(item[3] == "%" for item in pending):
                if numeric(value) != 100:
                    pending = []
                    continue
                suffix, extra = "%", ()
            elif not unit and context and index - context[0] <= len(pending) + 6:
                suffix, extra = "%", (context[1],)
            else:
                suffix, extra = (" балл." if ru else " points"), ()
            return [Fact(f"{category(label, ru)} — {value}{suffix}", (evidence,) + extra)
                    for evidence, label, value, _ in pending]
        pending = []
    return []


def _columns(rows, ru):
    for index, row in enumerate(rows):
        cells = [v.strip() for v in row.text.split("|")]
        if not 4 <= len(cells) <= 10 or not re.search(r"\btotal\b", cells[0], re.I):
            continue
        if not all(re.fullmatch(NUMBER + r"\s*%", val) for val in cells[1:]):
            continue
        values = [s.rstrip("% ") for s in cells[1:]]
        if numeric(values[-1]) != 100 or sum(map(numeric, values[:-1])) != 100:
            continue
        for heading in reversed(rows[max(0, index - 10):index]):
            labels = [v.strip() for v in heading.text.split("|")]
            if (len(labels) != len(cells) or not TOTAL.search(labels[-1]) or
                    not all(labels[1:-1]) or not any(CATEGORY.search(c) for c in labels[1:-1])):
                continue
            facts = []
            for col, (label, value) in enumerate(zip(labels[1:-1], values[:-1]), 1):
                if re.search(r"\d.+valuation", label, re.I):
                    number = re.search(r"\d+", label)[0]
                    label = ("Оценивание " if ru else "Evaluation ") + number
                evidence = [heading, row]
                if re.search("exam", label, re.I):
                    for detail in rows[max(0, index-6):index]:
                        parts = detail.text.split("|")
                        if len(parts) == len(cells) and re.search(r"\bessay\b", parts[col], re.I):
                            evidence.append(detail)
                            label = "Экзамен (эссе)" if ru else "Final exam (essay)"
                            break
                facts.append(Fact(f"{category(label, ru)} — {value}%", tuple(evidence)))
            return facts
    return []


def _calculation(blocks, ru):
    # "Both attestations" is an aggregate. Never assume equal shares.
    for index, row in enumerate(blocks):
        each = EACH.search(row.text)
        if not each:
            continue
        for part in blocks[index:index + 3]:
            exam = EXAM.search(part.text, each.end() if part is row else 0)
            if exam:
                a, b = each[1], exam[1]
                total = numeric(a) * 2 + numeric(b)
                label = "Две аттестации и экзамен" if ru else "Two attestations and the exam"
                units = "баллов" if ru else "points"
                return Fact(f"{label} — {a} + {a} + {b} = {total} {units}.",
                            (row.excerpt(*each.span()), part.excerpt(*exam.span())))
    return None


def _partial(blocks, ru):
    facts = []
    for pattern, label in [
        (PRIOR, "До экзамена" if ru else "Before the final"),
        (EXAM_TOTAL, "Экзамен" if ru else "Final exam"),
        (MIDTERM, "В том числе Midterm" if ru else "Midterm"),
    ]:
        for part in blocks:
            found = pattern.search(part.text)
            if found:
                units = "баллов" if ru else "points"
                facts.append(Fact(f"{label} — до {found[1]} {units}.", (part.excerpt(*found.span()),)))
                break
    return facts


def grades(blocks, ru, *, calculation):
    rows = list(lines(blocks))
    weights = _vertical(rows, ru) or _columns(rows, ru)
    formula = _calculation(blocks, ru) if calculation or not weights else None
    if weights or formula:
        return ([formula] if formula else []) + weights, bool(weights)
    return _partial(blocks, ru), False


def exam_weight(blocks, ru, midterm=False):
    """An explicitly labelled exam row is useful even without a total."""
    kind = r"mid[ -]?term" if midterm else "final"
    label = re.compile(rf"^{kind}\s+exam(?:ination)?\b", re.I)
    for row in lines(blocks):
        match = WEIGHT.fullmatch(row.text)
        if not match or not label.search(match[1]) or not match[3]:
            continue
        if not re.fullmatch(r"(?:\s*(?:is )?worth)?\s*", label.sub("", match[1]), re.I):
            continue
        if match[3] == "%" and numeric(match[2]) > 100:
            continue
        suffix = "%" if match[3] == "%" else " балл." if ru else " points"
        name = "Промежуточный экзамен" if ru and midterm else category(label.search(match[1])[0], ru)
        return [Fact(f"{name} — {match[2]}{suffix}", (row,))]
    return []
