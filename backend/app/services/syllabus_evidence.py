"""Course-local evidence for structured syllabus questions.

All renderable facts carry slices of the authorized source rows. A legacy
DOCX stored each cell in a different chunk, so reconstruct a row only for
matching, and keep each original chunk as a separate clickable citation.
"""
from dataclasses import dataclass
from itertools import groupby
import re

MAX_CITATIONS = 32


@dataclass(frozen=True)
class Passage:
    text: str
    refs: tuple[dict, ...]

    @property
    def locator(self):
        return self.refs[0]["page_or_section"].split(",cell:")[0]

    def excerpt(self, start, end):
        """Slice an actual source, never a translated or normalized string."""
        if len(self.refs) != 1:
            offset = 0
            chosen = []
            for row in self.refs:
                stop = offset + len(row["quote"])
                if start < stop and end > offset:
                    chosen.append(row)
                offset = stop + len(" | ")
            return Passage(" | ".join(r["quote"] for r in chosen), tuple(chosen)) if chosen else self
        start += len(self.text[start:end]) - len(self.text[start:end].lstrip())
        end = start + len(self.text[start:end].rstrip())
        # Persistence and display both locate a substring. Include just
        # enough surrounding context to disambiguate repeated sentences.
        while self.text.find(self.text[start:end]) != self.text.rfind(self.text[start:end]):
            start, end = max(0, start - 16), min(len(self.text), end + 16)
        text = self.text[start:end]
        return Passage(text, (dict(self.refs[0], quote=text),))


@dataclass(frozen=True)
class Fact:
    text: str
    evidence: tuple[Passage, ...]


def passages(rows):
    def unit(row):
        locator = row["page_or_section"]
        cell = re.fullmatch(r"(table:\d+,row:\d+),cell:\d+", locator)
        return row["document_id"], cell[1] if cell else row["chunk_id"]

    for _, group in groupby(rows, unit):
        sources = tuple(group)
        yield Passage(" | ".join(row["quote"] for row in sources), sources)


def lines(blocks):
    for passage in blocks:
        for match in re.finditer(r"[^\r\n]+", passage.text):
            if match[0].strip():
                yield passage.excerpt(*match.span())


class References:
    def __init__(self, rows):
        self.original = {row["chunk_id"]: row for row in rows}
        self.numbers = {}
        self.items = []

    def mark(self, fact):
        sources = [row for passage in fact.evidence for row in passage.refs]
        if not sources or len(self.numbers.keys() | {row["chunk_id"] for row in sources}) > MAX_CITATIONS:
            return ""
        indexes = []
        for row in sources:
            key = row["chunk_id"]
            original = self.original[key]["quote"]
            index = self.numbers.get(key)
            if not row["quote"] or row["quote"] not in original:
                raise ValueError("unverified excerpt")
            if index is None:
                index = len(self.items) + 1
                self.numbers[key] = index
                self.items.append(dict(row))
            else:
                # A chunk can support several facts. Preserve a single
                # contiguous span so that history and source highlighting agree.
                existing = self.items[index - 1]
                before, after = existing["quote"], row["quote"]
                a, b = original.index(before), original.index(after)
                existing["quote"] = original[min(a, b):max(a + len(before), b + len(after))]
            if index not in indexes:
                indexes.append(index)
        return fact.text + " " + "".join(f"[{n}]" for n in indexes)


EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w-])")
PERSON = re.compile(
    r"(?:^|\n)\s*(?:course\s+)?(?:instructors?|lecturer|professor|teacher|преподаватель)"
    r"(?:[’']s?|s[’'])?(?:\s+full\s+name)?\s*[:;–—-][ \t]*([^\n|]{2,170})", re.I)
ROLE = re.compile(r"\b(?:senior[- ]|assistant\s+|associate\s+)?(?:lecturer|professor|instructor|teacher)\b", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d ()–-]{6,22}\d)(?!\d)")
CONTACT_CONTEXT = re.compile(r"\b(?:instructors?|teachers?|lecturers?|professors?|contacts?|e-?mail|"
                             r"преподавател\w*|контакт\w*|почт\w*)\b", re.I)
UNRELATED = re.compile(r"\b(?:teaching assistant|course assistant|lab assistant|TA|tutor|"
                       r"help\s*desk|support|registrar|admissions|library|hotline|coordinator|"
                       r"ассистент|служба поддержки)\b", re.I)


def other_contact(context):
    """Follow changes of role even when a contact is on the next line."""
    unrelated = max((m.start() for m in UNRELATED.finditer(context)), default=-1)
    teacher = max((m.start() for m in ROLE.finditer(context)), default=-1)
    return unrelated > teacher


def _name(value):
    value = ROLE.sub("", value.split(",")[0]).strip(" :.-")
    if 2 <= len(value.split()) <= 6 and re.fullmatch(r"[^\W\d_][^\d_@|:;/]{2,75}", value):
        return value
    return ""


def contacts(blocks):
    names, addresses, phones = {}, {}, {}
    context = ""
    for block in blocks:
        text = block.text
        if len(text) > 2500:
            continue
        for match in PERSON.finditer(text):
            for value in re.split(r",\s*|\s+and\s+", match[1]):
                name = _name(value)
                if name and not re.search(r"^(?:phd|m\.?sc|candidate|office|according to)\b", name, re.I):
                    names.setdefault(name.casefold(), Fact(name, (block.excerpt(*match.span()),)))
        scope = context + "\n" + text
        for match in EMAIL.finditer(text):
            address = match[0]
            local_context = scope[:len(context) + 1 + match.start()][-740:]
            if other_contact(local_context):
                continue
            if UNRELATED.search(address.split("@")[0]):
                continue
            matches_name = any(word in address.lower().split("@")[0] for name in names
                               for word in name.split() if len(word) > 2)
            if not matches_name and not CONTACT_CONTEXT.search(local_context):
                continue
            evidence = block.excerpt(*match.span()) if len(block.refs) > 1 else block
            if "|" in text:
                name = _name(text.split("|", 1)[0])
                if name and (ROLE.search(text.split("|", 1)[0]) or
                             any(word.lower() in address.split("@")[0].lower() for word in name.split()) or
                             re.search(r"instructor|lecturer|teacher|преподаватель", context, re.I)):
                    name_source = block.excerpt(0, text.index("|")) if len(block.refs) > 1 else block
                    names.setdefault(name.casefold(), Fact(name, (name_source,)))
            else:
                evidence = block.excerpt(text.rfind("\n", 0, match.start()) + 1, match.end())
            addresses.setdefault(address.lower(), Fact(address, (evidence,)))
        if CONTACT_CONTEXT.search(scope) and re.search(r"\b(?:tel\.?|telephone|phone|моб\.?|телефон)\b", scope, re.I):
            for match in PHONE.finditer(text):
                number = match[0]
                if (not other_contact(scope[:len(context) + 1 + match.start()])
                        and len(re.sub(r"\D", "", number)) >= 7):
                    phones.setdefault(number, Fact(number, (block.excerpt(*match.span()),)))
        context = scope[-500:]
    return list(names.values())[:6], list(addresses.values())[:6], list(phones.values())[:6]


EXCEPTION = re.compile(
    r"\b(?:unless|except|without|provided that|however|subject to|but|only if|other than|excluding)\b", re.I)
FOLLOWING_EXCEPTION = re.compile(
    r"\s*(?:however\b|except(?:ion)?s?\b|unless\b|but\b|this (?:does not apply|excludes)\b|"
    r"(?:approved )?extensions? (?:may|are|can)\b|in exceptional cases\b)[^.!?;]*[.!?;]?", re.I)


def first_fact(blocks, pattern, render, *, guard=None, ru=False):
    for index, block in enumerate(blocks):
        for match in pattern.finditer(block.text):
            if guard and guard.search(match[0]):
                continue
            # Do not truncate a condition or exception into a categorical rule.
            before = re.split(r"[.!?;]", block.text[:match.start()])[-1]
            after, *tail = re.split(r"[.!?;]", block.text[match.end():], maxsplit=1)
            if EXCEPTION.search(before + match[0] + after) or re.search(r"\bif\b", after, re.I):
                continue
            rule = block.excerpt(*match.span())
            # A limiting condition can be its own sentence or the next
            # paragraph. Keep its source as well as the main rule.
            following = block
            start = len(block.text) - len(tail[0]) if tail else len(block.text)
            if not block.text[start:].strip() and index + 1 < len(blocks):
                following, start = blocks[index + 1], 0
            exception = FOLLOWING_EXCEPTION.match(following.text, start)
            if not exception:
                return Fact(render(match), (rule,))
            if not exception[0].rstrip().endswith((".", "!", "?")) or len(exception[0]) > 360:
                continue
            condition = following.excerpt(*exception.span())
            prefix = "Общее правило и оговорка из источника" if ru else "Rule and qualification in the source"
            return Fact(f"{prefix} — «{match[0]}». «{exception[0].strip()}»", (rule, condition))
    return None


DURATION = (r"exam(?:ination)?\s+(?:duration\s*(?:is|:)?|lasts|takes)\s*"
            r"(\d{1,3})\s*(min(?:ute)?s?|hours?)\b")
UNCERTAIN = re.compile(r"\b(?:not|never|may|might|could|instead|unless|would|doesn['’]t|won['’]t)\b", re.I)
ABSENCE = re.compile(
    r"(?:miss(?:es|ed)?|absent for)\s+(more than|over)\s+(\d{1,3})\s*%\s+of\s+(?:the\s+)?"
    r"(?:lessons|classes|lectures)[^.!?;]{0,80}?\b(?:receives?|gets?|results? in|grade of)"
    r"\s+(?:an?\s+)?[«“\"]?F\b(?:\s*\(Fail\))?", re.I)
LATE = re.compile(
    r"(?:(?:TSIS|SIS)(?:\s*/\s*(?:SIS|TSIS))?\s+assessment.{0,240}?)?"
    r"late submissions are not (?:allowed|accepted)\b", re.I | re.S)
UPLOAD = re.compile(
    r"(?:practical work|assignments?) must be uploaded to (?:the )?([\w-]+).{0,135}?"
    r"before the (?:specified )?deadline.{0,120}?(?:score of (?:zero|0)|(?:zero|0) points?)", re.I | re.S)
PLAGIARISM = re.compile(
    r"plagiari[sz](?:ed|m)\b[^.!?]{0,160}?(?:(?P<zero>(?:zero|\b0) points?)"
    r"(?P<resit> with no possibility to resubmit(?: the work)?)?|"
    r"(?P<fail>(?:receives?|gets?|grade of)\s*[«\"“]?\s*F\b(?:\s*\(Fail\))?))", re.I)


def policy(blocks, field, ru, *, midterm=False):
    if field == "duration":
        def duration(m):
            hours = m[2].lower().startswith("h")
            unit = ("ч" if hours else "мин") if ru else ("h" if hours else "min")
            if midterm:
                return (f"Промежуточный экзамен длится {m[1]} {unit}." if ru else
                        f"The midterm lasts {m[1]} {unit}.")
            return (f"Итоговый экзамен длится {m[1]} {unit}." if ru else
                    f"The final exam lasts {m[1]} {unit}.")

        kind = r"mid[ -]?term" if midterm else "final"
        return first_fact(blocks, re.compile(rf"\b{kind}\s+{DURATION}", re.I), duration, ru=ru)
    if field == "absence":
        return first_fact(blocks, ABSENCE, lambda m: (
            f"За пропуск более {m[2]}% занятий ставят F." if ru
            else f"Missing more than {m[2]}% of classes results in F."), guard=UNCERTAIN, ru=ru)
    if field == "late":
        late = first_fact(blocks, LATE, lambda m: (
            "Просроченные работы не принимаются." if ru else "Late submissions are not allowed."), ru=ru)
        if late:
            return late
        return first_fact(blocks, UPLOAD, lambda m: (
            f"Работу нужно загрузить в {m[1]} до дедлайна. За просрочку ставят ноль." if ru
            else f"Upload to {m[1]} before the deadline. Late work receives zero."), ru=ru)
    if field == "plagiarism":
        def penalty(m):
            if m["fail"]:
                return "За плагиат ставят F." if ru else "Plagiarism results in F."
            if m["resit"]:
                return ("За плагиат ставят 0 баллов без права пересдачи." if ru
                        else "Plagiarized work gets zero points with no resubmission.")
            return "За плагиат ставят 0 баллов." if ru else "Plagiarized work gets zero points."

        return first_fact(blocks, PLAGIARISM, penalty, guard=UNCERTAIN, ru=ru)
    return None
