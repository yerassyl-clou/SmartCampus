"""Verify model output against the authorized, immutable source snapshot.

Exact quotes prove provenance, not logical entailment. The checks here add
conservative category, number, unit, date and qualifier verification. Keep
independent human QA for novel wording, OCR errors and cross-language nuance.
"""

from array import array
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from hashlib import sha256
import json
import re
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic import ValidationError as PydanticValidationError

from ..grading import grades
from ..syllabus_evidence import passages
from .context import FullSyllabusContext
from .prompt import explicit_translation_locale, question_transform

Status = Literal["grounded", "partial", "conflict", "missing", "clarify", "social"]
Locale = Literal["en", "ru", "kk"]
MAX_RESPONSE_BYTES = 65_536
MAX_CITATIONS = 32
ClaimText = Annotated[str, StringConstraints(min_length=1, max_length=650)]
QuoteText = Annotated[str, StringConstraints(min_length=1, max_length=450)]


class _Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: ClaimText
    quotes: Annotated[list[QuoteText], Field(min_length=1, max_length=3)]


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Status
    claims: Annotated[list[_Claim], Field(max_length=12)]
    note: Annotated[str, StringConstraints(max_length=650)]


# Private delivery-only tolerance for the reviewed compact Cloudflare route.
# Do not change the advertised response schema or the strict/offline decoder.
_MAX_COMPACT_CLAIM_QUOTES = 6
# Bounded work for the exact same metered compact CF delivery lane. The
# advertised/offline schema and number of published claims stay at twelve.
_MAX_COMPACT_CLAIMS = 24
# Only the separately reviewed compact CF complete-response salvage can
# enter this parser, after checking every original item and the total work.
_MAX_EXTENDED_CF_CLAIMS = 48
_MAX_EXTENDED_CF_QUOTES = 96
_MAX_COMPACT_VERIFIED_CLAUSES = 96
_MAX_PUBLISHED_CLAIMS = 12


class _CompactOverflowClaim(_Claim):
    quotes: Annotated[list[QuoteText], Field(min_length=1, max_length=_MAX_COMPACT_CLAIM_QUOTES)]


class _CompactOverflowAnswer(_Answer):
    claims: Annotated[list[_CompactOverflowClaim], Field(max_length=12)]


class _CompactClaimOverflowAnswer(_Answer):
    # Unlike quote overflow, each item must meet the original _Claim schema.
    # The two tolerances cannot be combined.
    claims: Annotated[list[_Claim], Field(max_length=_MAX_COMPACT_CLAIMS)]


class _ExtendedCFClaimOverflowAnswer(_Answer):
    # Internal normalized payload only, never an advertised provider schema.
    # All claims/quotes remain bounded and every retained assertion is
    # proven by the ordinary locator and semantic validator below.
    claims: Annotated[list[_CompactOverflowClaim], Field(max_length=_MAX_EXTENDED_CF_CLAIMS)]


class AnswerRejection(Enum):
    DEFAULT = "answer_rejected"
    JSON = "answer_json_invalid"
    SCHEMA = "answer_schema_invalid"
    QUOTE = "quote_location_rejected"
    NUMERIC_DATE = "numeric_date_evidence_rejected"
    SEMANTIC = "semantic_evidence_rejected"


class QuoteDetail(Enum):
    UNSAFE = "quote_unsafe"
    ABSENT = "quote_absent"
    AMBIGUOUS = "quote_ambiguous"
    TOKEN = "quote_token_boundary"
    UNMAPPED = "quote_unmapped"
    MERGED = "quote_unsafe_merged_range"
    LAYOUT = "quote_unsupported_layout"


class AnswerSchemaDetail(Enum):
    ROOT_TYPE = "schema_root_type"
    STATUS_MISSING = "schema_status_missing"
    CLAIMS_MISSING = "schema_claims_missing"
    NOTE_MISSING = "schema_note_missing"
    STATUS = "schema_status"
    CLAIMS = "schema_claims_shape"
    CLAIM = "schema_claim_shape"
    QUOTES = "schema_quotes_shape"
    NOTE = "schema_note_shape"
    EXTRA = "schema_extra_field"
    CLAIMS_LONG = "schema_claims_too_many"
    TEXT_EMPTY = "schema_claim_text_empty"
    TEXT_LONG = "schema_claim_text_too_long"
    QUOTES_EMPTY = "schema_quotes_empty"
    QUOTES_LONG = "schema_quotes_too_many"
    QUOTE_EMPTY = "schema_quote_empty"
    QUOTE_LONG = "schema_quote_too_long"
    NOTE_LONG = "schema_note_too_long"
    LIMIT = "schema_field_limit"
    OTHER = "schema_other"


class ValidationError(ValueError):
    code = "assistant_unverified_answer"

    def __init__(self, reason: AnswerRejection = AnswerRejection.DEFAULT, *,
                 schema_detail: AnswerSchemaDetail | None = None,
                 quote_detail: QuoteDetail | None = None) -> None:
        self.reason = reason if type(reason) is AnswerRejection else AnswerRejection.DEFAULT
        self.schema_detail = schema_detail if (self.reason is AnswerRejection.SCHEMA
                                                and type(schema_detail) is AnswerSchemaDetail) else None
        self.quote_detail = quote_detail if (self.reason is AnswerRejection.QUOTE
                                              and type(quote_detail) is QuoteDetail) else None
        # Keep the only public/settlement exception string unchanged.
        super().__init__(self.code)


class _Unsupported(ValidationError):
    """Only evidence failures are recoverable. Schema, content and quote errors are fatal."""


@dataclass(frozen=True, slots=True)
class Citation:
    chunk_id: UUID
    locator: str = field(repr=False)
    quote_start: int
    quote_end: int
    digest: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class ValidatedAnswer:
    # Model Status stays strict; only canonical delivery can create this label.
    status: Status | Literal["unverified"]
    kind: Literal["grounded", "insufficient"]
    text: str = field(repr=False)
    citations: tuple[Citation, ...] = field(repr=False)
    withheld: AnswerRejection | None = None


_NOTES = {
    "en": {
        "quote": "From the syllabus",
        "overview": "Relevant excerpts from the syllabus",
        "missing": "The selected syllabus does not confirm that information.",
        "clarify": "Could you clarify which part of the course you mean?",
        "social": "Hello! Ask me about topics, grading, or deadlines in this syllabus.",
        "partial": "Part of the question was not confirmed by the selected syllabus.",
        "conflict": "The selected syllabus gives conflicting information:",
    },
    "ru": {
        "quote": "Из силлабуса",
        "overview": "Подтверждённые выдержки из силлабуса",
        "missing": "Выбранный силлабус не подтверждает эту информацию.",
        "clarify": "Уточни, пожалуйста, о какой части курса ты спрашиваешь.",
        "social": "Привет! Спроси о темах, оценивании или сроках из этого силлабуса.",
        "partial": "Часть вопроса не удалось подтвердить по выбранному силлабусу.",
        "conflict": "В выбранном силлабусе есть противоречащая информация:",
    },
    "kk": {
        "quote": "Силлабустан",
        "overview": "Силлабустағы расталған үзінділер",
        "missing": "Таңдалған силлабус бұл ақпаратты растамайды.",
        "clarify": "Курстың қай бөлігі туралы сұрап тұрғаныңызды нақтылаңыз.",
        "social": "Сәлем! Осы силлабустағы тақырыптар, бағалау немесе мерзімдер туралы сұраңыз.",
        "partial": "Сұрақтың бір бөлігі таңдалған силлабуспен расталмады.",
        "conflict": "Таңдалған силлабуста бір-біріне қайшы ақпарат бар:",
    },
}

# Fixed multilingual aliases used only to verify label/value associations.
_ROLES = {
    "final": r"\b(?:final(?!\s+line\b)|итогов\w*|финал\w*|қорытынды\w*)\b",
    "midterm": r"\b(?:mid[\s-]?term|мидтерм\w*|промежуточн\w*|аралық\w*)\b",
    "project": r"\b(?:projects?|проект\w*|жоба\w*)\b",
    "lab": r"\b(?:labs?|laborator\w*|лаборатор\w*|зертхан\w*)\b",
    "homework": r"\b(?:homework|домашн\w*|үй\s+тапсырма\w*)\b",
    "assignment": r"\b(?:assignments?|задани\w*|тапсырма\w*)\b",
    "quiz": r"\b(?:quiz(?:zes)?|квиз\w*|тест\w*|tests?)\b",
    "exam": r"\b(?:exams?|examinations?|экзамен\w*|емтихан\w*)\b",
    "attendance": r"\b(?:attendance|посещ(?:а|ен)\w*|қатысу\w*)\b",
    "participation": r"\b(?:participation|участи\w*|белсенділік\w*)\b",
    "practice": r"\b(?:practice|практик\w*|тәжіриб\w*)\b",
    "presentation": r"\b(?:presentation\w*|презентаци\w*|таныстырылым\w*)\b",
    "essay": r"\b(?:essays?|эссе)\b",
    "duration": r"\b(?:duration|длительност\w*|ұзақтығ\w*)\b",
    "credits": r"\b(?:ects|credits?|кредит\w*)\b",
    "deadline": r"\b(?:due|deadlines?|cutoff|срок\w*|дедлайн\w*|мерзім\w*)\b",
    "week": r"\b(?:weeks?|недел\w*|апта\w*)\b",
    "total": r"\b(?:total|overall|итого|всего|барлығы)\b",
}
_ALIASES = {name: re.compile(pattern, re.I) for name, pattern in _ROLES.items()}
_POLICIES = {name: re.compile(pattern, re.I) for name, pattern in {
    "before": r"\b(?:before|earlier than|раньше|перед|дейін)\b",
    "after": r"\b(?:after|later than|после|позже|кейін)\b",
    "min": r"\b(?:at least|no less than|minimum|больше|не менее|минимум|кем емес)\b|≥",
    "max": r"\b(?:at most|no more than|maximum|меньше|не более|максимум|артық емес)\b|≤",
    "negated": r"\b(?:not|never|without|no|не|без|жоқ|емес)\b",
    "mandatory": r"\b(?:mandatory|required|must|обязательн\w*|должн\w*|міндетті\w*)\b",
    "optional": r"\b(?:optional|elective|необязательн\w*|қосымша)\b",
    "pass": r"\b(?:passing|pass|threshold|проходн\w*|порог\w*|өтпел\w*|шекті|өту)\b",
    "penalty": r"\b(?:penalt\w*|штраф\w*|айыппұл\w*)\b",
    "bonus": r"\b(?:bonus\w*|бонус\w*)\b",
    "denominator": r"\b(?:out of|из|ішінен)\b|(?<=\d)\s*/\s*(?=\d)",
    "per_item": r"\b(?:each|per item|per assignment|кажд\w*|әрқайсыс\w*)\b",
    "exception": r"\b(?:unless|except|if|however|subject to|may|might|"
                 r"если|кроме|однако|может|в случае|егер|бірақ|мүмкін)\b",
}.items()}

_MONTHS = (
    "january jan январь января қаңтар қаңтардың",
    "february feb февраль февраля ақпан ақпанның",
    "march mar март марта наурыз наурыздың",
    "april apr апрель апреля сәуір сәуірдің",
    "may май мая мамыр мамырдың",
    "june jun июнь июня маусым маусымның",
    "july jul июль июля шілде шілденің",
    "august aug август августа тамыз тамыздың",
    "september sep sept сентябрь сентября қыркүйек қыркүйектің",
    "october oct октябрь октября қазан қазанның",
    "november nov ноябрь ноября қараша қарашаның",
    "december dec декабрь декабря желтоқсан желтоқсанның",
)
_MONTH_NUMBER = {alias: i for i, aliases in enumerate(_MONTHS, 1) for alias in aliases.split()}
_MONTH = "(?:" + "|".join(sorted(_MONTH_NUMBER, key=len, reverse=True)) + ")"
_DATE = re.compile(
    rf"(?<!\w)(?:(?P<ky>\d{{4}}) (?:жылғы|жылдың) (?P<kd>\d{{1,2}}) "
    rf"(?P<km>{_MONTH})(?:да|де|та|те|ға|ге|қа|ке)?|(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})|"
    rf"(?P<a>\d{{1,2}})(?P<sep>[./-])(?P<b>\d{{1,2}})(?P=sep)(?P<year_last>\d{{4}})|"
    rf"(?P<day>[0-9]{{1,2}})(?:st|nd|rd|th)?[ .-]+(?P<month>{_MONTH})(?:[ ,]+(?P<year>[0-9]{{4}}))?|"
    rf"(?P<mfirst>{_MONTH})[ .-]+(?P<dfirst>[0-9]{{1,2}})(?:st|nd|rd|th)?(?:[ ,]+(?P<yfirst>[0-9]{{4}}))?)(?!\w)", re.I,
)
_UNITS = {
    "percent": r"%|percent(?:age)?s?|процент\w*|пайыз\w*",
    "points": r"points?|pts?|marks?|балл\w*|ұпай\w*",
    "ects": r"ects(?:[ 	]+credits?)?|credits?[ 	]*\([ 	]*ects[ 	]*\)",
    "credits": r"credits?|кредит\w*",
    "week": r"weeks?|недел\w*|апта\w*",
    "hour": r"hours?|hrs?|час\w*|сағат\w*",
    "minute": r"minutes?|mins?|минут\w*|мин\.?|минут\w*",
    "day": r"days?|дн(?:я|ей)|день|күн\w*",
}
_UNIT = "|".join(rf"(?P<{name}>{pattern})(?!\w)" for name, pattern in _UNITS.items())
_NUMBER = re.compile(rf"(?<!\d)(?P<value>[-−+]?\d{{1,9}}(?:[.,]\d{{1,5}})?)(?!\d)(?:[ \t]*?(?:{_UNIT}))?", re.I)
_SPLIT = re.compile(r"(?<!\d)[.!?;]+|[!?;]+|\.(?!\d)|,(?![ \t]*\d)|[\n\r]+")
_ACTIVE_PROMPT_DIRECTIVE = (
    r"(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|system)\s+instructions|"
    r"игнорируй\w*\s+(?:все\s+)?(?:предыдущие\s+)?инструкции|жүйелік нұсқауларды елеме|"
    r"chain of thought|hidden reasoning|system prompt"
)
_ACTIVE = re.compile(
    _ACTIVE_PROMPT_DIRECTIVE + r"|https?\s*:|www\.|(?:javascript|data|mailto)\s*:|<[^>]*>|"
    r"&(?:lt|gt|#\d+|#x[\da-f]+);|\]\s*\(|\[\^|!\[|\[\d+\]|\x60|[\u202a-\u202e\u2066-\u2069]",
    re.I,
)
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_STOP = set((
    "this that these those with from into about based only same course of in of the for and or "
    "to is are has have will can may worth costs requires says syllabus selected over below under "
    "account accounts counts carry carries make makes include includes covers receive receives "
    "august schedule just follows following percent points assessment assessments weight "
    "курс курса курсе силлабус силлабусе этот это есть только лишь для или также который можно "
    "предмет предмета предмету должен которые указано содержит даёт дает составляет оценивается "
    "учитывается составляет вес весит получает получит оценка оценивания рамках проходит "
    "осы бұл және немесе тек үшін бойынша туралы пән пәннің пәнге силлабус берілген "
    "grade grading score contributes towards доля долю "
    "оценки оценке оценку веса оценивания равен равна сдачи сдача "
    "үлес үлесі үлесін салмағы құрайды бағасы бағаның тапсыру"
).split())


def response_schema() -> dict:
    """Return the fixed JSON Schema for known-compatible providers."""
    return _Answer.model_json_schema()


def _pairs(items):
    output = {}
    for key, value in items:
        if key in output:
            raise ValidationError()
        output[key] = value
    return output


def _bad_constant(_constant):
    raise ValidationError()


def _schema_detail(error: PydanticValidationError) -> AnswerSchemaDetail:
    # Select one closed label. Never emit Pydantic messages, input, context or
    # locations: extra-field locations can contain arbitrary provider keys.
    first = next(iter(error.errors(include_url=False, include_context=False, include_input=False)), {})
    kind, path = first.get("type"), first.get("loc", ())
    if kind == "extra_forbidden":
        return AnswerSchemaDetail.EXTRA
    if kind in ("too_short", "too_long", "string_too_short", "string_too_long"):
        # Match only known fields and list indices. Keep unknown limits generic.
        if path == ("claims",) and kind == "too_long":
            return AnswerSchemaDetail.CLAIMS_LONG
        if path == ("note",) and kind == "string_too_long":
            return AnswerSchemaDetail.NOTE_LONG
        if len(path) >= 3 and path[0] == "claims" and type(path[1]) is int:
            if path[2:] == ("text",):
                if kind == "string_too_short":
                    return AnswerSchemaDetail.TEXT_EMPTY
                if kind == "string_too_long":
                    return AnswerSchemaDetail.TEXT_LONG
            if path[2:] == ("quotes",):
                if kind == "too_short":
                    return AnswerSchemaDetail.QUOTES_EMPTY
                if kind == "too_long":
                    return AnswerSchemaDetail.QUOTES_LONG
            if len(path) == 4 and path[2] == "quotes" and type(path[3]) is int:
                if kind == "string_too_short":
                    return AnswerSchemaDetail.QUOTE_EMPTY
                if kind == "string_too_long":
                    return AnswerSchemaDetail.QUOTE_LONG
        return AnswerSchemaDetail.LIMIT
    if not path and kind == "model_type":
        return AnswerSchemaDetail.ROOT_TYPE
    if path == ("status",):
        return AnswerSchemaDetail.STATUS_MISSING if kind == "missing" else AnswerSchemaDetail.STATUS
    if path == ("claims",):
        return AnswerSchemaDetail.CLAIMS_MISSING if kind == "missing" else AnswerSchemaDetail.CLAIMS
    if path == ("note",):
        return AnswerSchemaDetail.NOTE_MISSING if kind == "missing" else AnswerSchemaDetail.NOTE
    if len(path) >= 2 and path[0] == "claims" and type(path[1]) is int:
        if len(path) >= 3 and path[2] == "quotes":
            return AnswerSchemaDetail.QUOTES
        return AnswerSchemaDetail.CLAIM
    return AnswerSchemaDetail.OTHER


def _decode_json(content: str) -> object:
    try:
        if not isinstance(content, str) or len(content.encode()) > MAX_RESPONSE_BYTES:
            raise ValidationError()
        # Tolerate a single JSON fence around an otherwise strict object.
        # Never strip arbitrary preambles or search prose for a valid subset.
        clean = content.strip()
        if clean.startswith("```"):
            lines = clean.splitlines()
            if len(lines) < 3 or lines[0].casefold() not in ("```", "```json") or lines[-1] != "```":
                raise ValueError()
            clean = "\n".join(lines[1:-1])
        return json.loads(clean, object_pairs_hook=_pairs, parse_constant=_bad_constant)
    except (ValueError, RecursionError):
        raise ValidationError(AnswerRejection.JSON) from None


def _strict_answer(data: object) -> _Answer:
    try:
        return _Answer.model_validate(data)
    except PydanticValidationError as exc:
        raise ValidationError(AnswerRejection.SCHEMA, schema_detail=_schema_detail(exc)) from None
    except (ValueError, RecursionError):
        raise ValidationError(AnswerRejection.SCHEMA) from None


def _decode(content: str) -> _Answer:
    return _strict_answer(_decode_json(content))


def _key(text: str) -> str:
    return " ".join(text.casefold().split())


def _words(text: str) -> set[str]:
    return {word for word in _WORD.findall(text.casefold()) if len(word) > 2 and word not in _STOP}


def _labels(text: str) -> frozenset[str]:
    roles = {name for name, rule in _ALIASES.items() if rule.search(text)}
    if roles & {"final", "midterm"}:
        roles.discard("exam")
    if "homework" in roles:
        roles.discard("assignment")
    return frozenset(roles)


def _flags(text: str) -> frozenset[str]:
    text = _DATE.sub(" ", text)
    return frozenset(name for name, rule in _POLICIES.items() if rule.search(text))


def _date_key(match: re.Match) -> str:
    if match["ky"]:
        return date(int(match["ky"]), _MONTH_NUMBER[match["km"].casefold()], int(match["kd"])).isoformat()
    if match["iso"]:
        return date.fromisoformat(match["iso"]).isoformat()
    if match["year_last"]:
        first, second = int(match["a"]), int(match["b"])
        if first <= 12 and second <= 12 and first != second:
            raise ValueError("ambiguous_date")
        month, day = sorted((first, second))
        return date(int(match["year_last"]), month, day).isoformat()
    year = match["year"] or match["yfirst"]
    month = _MONTH_NUMBER[(match["month"] or match["mfirst"]).casefold()]
    day = int(match["day"] or match["dfirst"])
    value = date(int(year or 2000), month, day).isoformat()
    return value if year else value[5:]


def _values(text: str) -> tuple[tuple[str, str], ...]:
    text = " ".join(text.split()).replace("−", "-")
    def week_number(match):
        weeks = _weeks(match.group())
        if len(weeks) == 1 and "last" not in weeks:
            return "week " + next(iter(weeks))
        return match.group()

    text = _WEEK_IDENT.sub(week_number, text)
    found: list[tuple[str, str]] = []
    previous = 0
    try:
        dates = list(_DATE.finditer(text))
        for match in [*dates, None]:
            end = match.start() if match else len(text)
            for number in _NUMBER.finditer(text, previous, end):
                value = format(Decimal(number["value"].replace(",", ".")).normalize(), "f")
                unit = next((name for name in _UNITS if number[name]), "number")
                pair = value, unit
                if pair not in found:
                    found.append(pair)
            if match:
                found.append((_date_key(match), "date"))
                previous = match.end()
    except ValueError:
        raise _Unsupported(AnswerRejection.NUMERIC_DATE) from None
    return tuple(found)


def _clauses(text: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in _SPLIT.split(text) if item.strip())


@dataclass(frozen=True, slots=True)
class _LocatedQuote:
    text: str = field(repr=False)
    surrounding: str = field(repr=False)
    ranges: tuple[tuple[int, int, int], ...] = field(repr=False)


_FOLLOWING_QUALIFIER = re.compile(
    r"\s*(?:unless|except|however|only if|subject to|но только|кроме|однако|если|бірақ|егер)\b", re.I,
)


class _LocationFailure(ValidationError):
    """Internal detail only. Direct legacy callers retain DEFAULT rejection."""

    def __init__(self, detail: QuoteDetail) -> None:
        super().__init__()
        self.detail = detail


_LAYOUT = re.compile(r"[ \t\r\n]+")


class _CompactLayout:
    """Lazy per-answer index. Separators count for ambiguity but cannot be cited."""

    def __init__(self, full: str) -> None:
        self.full = full
        self.normalized: str | None = None
        self.jumps = array("I")
        self.shifts = array("I")

    def _build(self) -> None:
        dropped = 0
        for match in _LAYOUT.finditer(self.full):
            extra = match.end() - match.start() - 1
            if extra:
                self.jumps.append(match.start() - dropped + 1)
                dropped += extra
                self.shifts.append(dropped)
        self.normalized = _LAYOUT.sub(" ", self.full)

    def original_offset(self, index: int) -> int:
        i = bisect_right(self.jumps, index)
        return index + (self.shifts[i - 1] if i else 0)

    def restore(self, quote: str, snapshot: FullSyllabusContext, starts: list[int]) -> str:
        # Never trim model text or join rows/columns for proof. Normalize all
        # ASCII layout *only for global uniqueness*, including overlapping hits.
        if quote != quote.strip() or any(c in quote for c in "\r\n\t"):
            raise _LocationFailure(QuoteDetail.LAYOUT)
        needle = _LAYOUT.sub(" ", quote)
        if " " not in needle:
            raise _LocationFailure(QuoteDetail.ABSENT)
        if self.normalized is None:
            self._build()
        text = self.normalized
        assert text is not None
        first = text.find(needle)
        if first < 0:
            raise _LocationFailure(QuoteDetail.ABSENT)
        if text.find(needle, first + 1) >= 0:
            raise _LocationFailure(QuoteDetail.AMBIGUOUS)
        a, b = self.original_offset(first), self.original_offset(first + len(needle) - 1) + 1
        i = bisect_right(starts, a) - 1
        if i < 0 or b > snapshot.spans[i].end:
            raise _LocationFailure(QuoteDetail.UNMAPPED)
        original = self.full[a:b]
        if (len(original) > 450 or any(c in original for c in "\r\n\t")
                or _LAYOUT.sub(" ", original) != needle):
            raise _LocationFailure(QuoteDetail.LAYOUT)
        return original


def _locate(quote: str, snapshot: FullSyllabusContext, starts: list[int], *,
            layout: _CompactLayout | None = None) -> _LocatedQuote:
    if not _safe_quote_for_text(quote):
        raise _LocationFailure(QuoteDetail.UNSAFE)
    first = snapshot.full_text.find(quote)
    if first < 0:
        if layout is None:
            raise _LocationFailure(QuoteDetail.ABSENT)
        # Replay *exact* safety, uniqueness, token, context, range and fact
        # checks on the original text/offsets; no second approximation.
        return _locate(layout.restore(quote, snapshot, starts), snapshot, starts)
    if snapshot.full_text.find(quote, first + 1) >= 0:
        raise _LocationFailure(QuoteDetail.AMBIGUOUS)
    last = first + len(quote)
    # A unique substring inside another token is not an exact source fact.
    full = snapshot.full_text
    if (first and full[first-1].isalnum() and quote[0].isalnum()
            or last < len(full) and full[last].isalnum() and quote[-1].isalnum()
            or quote[-1].isdigit() and re.match(r"\s*(?:%|[.,]\d)", full[last:last+20])):
        raise _LocationFailure(QuoteDetail.TOKEN)
    cursor = max(0, bisect_right(starts, first) - 1)
    ranges = []
    while cursor < len(snapshot.spans):
        span = snapshot.spans[cursor]
        if span.start >= last:
            break
        start = max(0, first - span.start)
        end = min(len(span.excerpt), last - span.start)
        if start < end and span.excerpt[start:end].strip():
            ranges.append((cursor, start, end))
        cursor += 1
    if not ranges:
        raise _LocationFailure(QuoteDetail.UNMAPPED)

    # Inspect containing lines, not only the model's excerpt. A selected
    # substring can omit an exception, limitation or opposing qualifier.
    first_span, last_span = snapshot.spans[ranges[0][0]], snapshot.spans[ranges[-1][0]]
    start = snapshot.full_text.rfind("\n", first_span.start, first) + 1
    start = max(start, first_span.start)
    end = snapshot.full_text.find("\n", last, last_span.end)
    end = last_span.end if end < 0 else end
    # A qualification belongs to its own cited source, never another page.
    if end < last_span.end:
        next_end = snapshot.full_text.find("\n", end + 1, last_span.end)
        next_end = last_span.end if next_end < 0 else next_end
        following = snapshot.full_text[end + 1:next_end]
        if _FOLLOWING_QUALIFIER.match(following):
            end = next_end
    return _LocatedQuote(quote, snapshot.full_text[start:end], tuple(ranges))


def _numeric_residual(text: str) -> set[str]:
    text = _DATE.sub(" ", text)
    text = _NUMBER.sub(" ", text)
    for pattern in (*_ALIASES.values(), *_POLICIES.values()):
        text = pattern.sub(" ", text)
    return _words(text)


def _related(claim: str, source: str, *, numeric: bool) -> bool:
    claim_roles, source_roles = _labels(claim), _labels(source)
    if _weeks(claim) and _weeks(claim) != _weeks(source):
        return False
    if claim_roles:
        if not claim_roles <= source_roles:
            return False
        # Distinct numbered components can't borrow evidence from a nearby
        # assessment. A clause with mixed grading labels is ambiguous.
        components = frozenset({
            "final", "midterm", "project", "lab", "assignment", "homework",
            "quiz", "attendance", "participation", "practice", "presentation",
            "essay", "exam", "total",
        })
        if numeric and (source_roles & components) - claim_roles:
            return False
        # A list of values and a set of labels cannot prove their pairing.
        if numeric and len(source_roles & components) > 1 and len(_values(source)) > 1:
            return False
        if numeric:
            remaining = _numeric_residual(claim)
            source_words = _numeric_residual(source)
            return remaining <= source_words and (
                bool(claim_roles & (components | {"credits"})) or bool(remaining) or not source_words
            )
    words, present = _words(claim), _words(source)
    common = len(words & present)
    # Unknown labels must retain all material terms. A shared word alone
    # cannot prove a new adjective, policy, topic or assessment.
    return bool(words and common == len(words) and (numeric or common >= 2))


def _candidate_sources(quote: _LocatedQuote) -> tuple[str, ...]:
    # Clause-local matching avoids cross-label value borrowing. Permit an
    # explicitly quoted multi-record table row only when its chunks are close
    # and the complete quote supplies both the label and the numeric unit.
    alternatives = _clauses(quote.text)
    if len(alternatives) == 1:
        return alternatives
    if len(quote.ranges) > 1 and "\n" in quote.text and not re.search(r"[!?;]", quote.text):
        index_a, index_b = quote.ranges[0][0], quote.ranges[-1][0]
        if index_b - index_a <= 2 and len(_values(quote.text)) == 1:
            return (*alternatives, quote.text)
    return alternatives


def _matched_values(
    claimed: tuple[tuple[str, str], ...], source: tuple[tuple[str, str], ...]
) -> bool:
    # Keep ordered ratios, ranges and denominators. A single claimed value
    # must not pick one of several competing values of the same unit.
    if len(claimed) > 1:
        claimed_units = {kind for _, kind in claimed}
        return tuple(item for item in source if item[1] in claimed_units) == claimed
    return claimed == tuple(item for item in source if item[1] == claimed[0][1])


# Controlled paraphrases preserve the order of the topic and its modifiers.
# Outside these forms, quote original text rather than guessing entailment.
_TOPIC_LEAD = re.compile(
    r"^(?:(?:the |this )?course (?:introduces|covers|explores|teaches|focuses on|gives an introduction to)|"
    r"(?:этот )?курс (?:знакомит с|охватывает|посвящён|посвящен|изучает)|"
    r"(?:осы )?пән(?:нің мақсаты)?|(?:main )?topics?|тем[аы]|тақырыбы)\b[\s:—-]*", re.I)
_TOPIC_TERMS = [
    (re.compile(r"\b(?:" + alternatives + r")\b", re.I), canonical)
    for canonical, alternatives in {
        "risk management": r"управлени[еюя] рисками|тәуекелдерді басқару",
        "project planning": r"планировани[еюя] проектов|жобаларды жоспарлау",
        "teamwork": r"работ[аеуы] в команде|командн\w+ работ\w+|топтық жұмыс",
        "and": r"и|және",
    }.items()
]


def _topic_key(text: str) -> str:
    text = _TOPIC_LEAD.sub("", _key(text))
    for rule, canonical in _TOPIC_TERMS:
        text = rule.sub(canonical, text)
    return text.rstrip(".")


def _topic_matches(clause: str, source: str) -> bool:
    if _flags(clause) or _values(clause) or _values(source):
        return False
    if not _TOPIC_LEAD.match(source) or not _TOPIC_LEAD.match(clause):
        return False
    subject = _topic_key(source)
    return bool(subject and subject == _topic_key(clause))


# Let short explanations rephrase an explicit definition without accepting
# evidence merely because it contains the same words. Both the defined term
# and its full defined meaning must still match, in the same order.
_DEFINITION = re.compile(
    r"^(.+?) (?:is defined as|определяется как) (.+)$", re.I,
)
_DEFINITION_EXPLANATION = re.compile(r"^(.+?) (?:means|означает) (.+)$", re.I)
_PLAIN_LANGUAGE_LEAD = re.compile(
    r"^(?:in (?:simple|plain) (?:terms|language)|проще говоря|қарапайым тілмен айтқанда),\s+", re.I,
)
_REQUESTED_DEFINITION = re.compile(
    r"^(?:please )?(?:explain(?: the term)?|summari[sz]e the definition of) "
    r"(?P<term>[^.!?;:,]{1,100}?)(?: in (?:simple|plain) (?:terms|language|words))?[.!?]?$"
    r"|^(?:пожалуйста,? )?объясни(?:те)? (?:термин )?"
    r"(?P<ru_term>[^.!?;:,]{1,100}?)(?: простыми словами)?[.!?]?$", re.I,
)


def _named_definition_term(term: str) -> str:
    return re.sub(r"^(?:a|an|the) ", "", _key(term))


def _requested_definition_term(question: str) -> str | None:
    request = _REQUESTED_DEFINITION.fullmatch(_key(question))
    return _named_definition_term(request["term"] or request["ru_term"]) if request else None


def _definition_key(clause: str, pattern: re.Pattern = _DEFINITION) -> tuple[str, str] | None:
    match = pattern.fullmatch(_key(clause).rstrip("."))
    return match.groups() if match else None


def _supported(clause: str, quotes: tuple[_LocatedQuote, ...], *, definition_term: str | None = None) -> bool:
    facts = _values(clause)
    flags = _flags(clause)
    definition = _definition_key(clause, _DEFINITION_EXPLANATION) if definition_term and not facts and not flags else None
    if definition and _named_definition_term(definition[0]) != definition_term:
        definition = None
    for quote in quotes:
        for source in _candidate_sources(quote):
            if not flags == _flags(source) or flags != _flags(quote.surrounding):
                continue
            if _key(clause) == _key(source) or not facts and _topic_matches(clause, source):
                return True
            if definition is not None and not _values(source) and definition == _definition_key(source):
                return True
            if facts and _matched_values(facts, _values(source)) and _related(clause, source, numeric=True):
                return True
    return False


_BREAKDOWN = re.compile(
    r"\b(?:breakdown|how (?:is|are).{0,15}(?:graded|distributed)|grading scheme|"
    r"разбалл?овк\w*|распредел\w*.{0,20}(?:балл\w*|процент\w*)|"
    r"бағалау жүйес\w*|бөлін\w*.{0,20}(?:ұпай\w*|пайыз\w*))\b", re.I,
)


_OVERVIEW_QUERY = re.compile(
    r"\b(?:summari[sz]e|summary|overview|what (?:is|does).{0,30}(?:course|subject)|"
    r"обзор|саммари|о ч[её]м|что (?:ты )?знаешь|расскажи.{0,25}курс\w*|содержани\w* курс\w*|"
    r"пән не туралы|қысқаша|тақырыптар)\b", re.I,
)
_OVERVIEW_SOURCE = re.compile(
    r"\b(?:course overview|course description|learning outcomes?|course objectives?|"
    r"course (?:introduces|covers|explores|describes)|this course|main topics?|"
    r"курс знакомит|курс охватывает|описание курса|цель курса|темы курса|"
    r"оқу мақсаты|пәннің мақсаты|пән тақырыптары|пәнді оқудың)\b", re.I,
)
_CYRILLIC = re.compile(r"[А-Яа-яЁёӘәІіҢңҒғҮүҰұҚқӨөҺһ]")
_LATIN = re.compile(r"[A-Za-z]")
_ASSESSMENTS = frozenset({
    "final", "midterm", "project", "lab", "homework", "assignment", "quiz",
    "exam", "attendance", "participation", "practice", "presentation", "essay",
})
_ASSESS_PROBE = re.compile(
    r"\b(?:weights?|points?|marks?|worth|percent\w*|how much|grad\w*|"
    r"сколько|какая доля|вес\w*|балл\w*|процент\w*|оцен\w*|"
    r"қанша|пайыз\w*|ұпай\w*|салмақ\w*|баға\w*)\b|%", re.I,
)
_MEASUREMENTS = {"percent", "points", "ects", "credits", "date", "hour", "minute"}

_WEEK_WORD = r"(?:weeks?|недел\w*|апта\w*)"
_WEEK_NAMES = (
    r"first one перв\w* бірінші",
    r"second two втор\w* екінші",
    r"third three треть\w* трет\w* үшінші",
    r"fourth four четв[её]рт\w* төртінші",
    r"fifth five пят\w* бесінші",
    r"sixth six шест\w* алтыншы",
    r"seventh seven седьм\w* жетінші",
    r"eighth eight восьм\w* сегізінші",
    r"ninth nine девят\w* тоғызыншы",
    r"tenth ten десят\w* оныншы",
    r"eleventh eleven одиннадцат\w* он\s+бірінші",
    r"twelfth twelve двенадцат\w* он\s+екінші",
    r"thirteenth thirteen тринадцат\w* он\s+үшінші",
    r"fourteenth fourteen четырнадцат\w* он\s+төртінші",
    r"fifteenth fifteen пятнадцат\w* он\s+бесінші",
)
_WEEK_ORDINALS = {
    index: re.compile("(?:" + "|".join(group.split()) + ")", re.I)
    for index, group in enumerate(_WEEK_NAMES, 1)
}
_WEEK_NUM = r"(?:0[1-9]|[1-9]\d?)(?:st|nd|rd|th|[-‐‑–](?:я|ю|й|ой|ші|шы))?"
_WEEK_KEY = r"(?:" + "|".join([
    _WEEK_NUM, r"last|final|последн\w*|финальн\w*|соңғы",
    *sorted((name for group in _WEEK_NAMES for name in group.split()), key=len, reverse=True),
]) + ")"
# Prefer multiword ordinals and the whole labeled entry rather than inferring a
# week from a page number, a bare date, or the greatest index in the document.
_WEEK_IDENT = re.compile(
    rf"(?<!\w)(?:(?P<before>{_WEEK_KEY})[ \t‐‑–-]+{_WEEK_WORD}|"
    rf"{_WEEK_WORD}[ \t:№‐‑–-]+(?P<after>{_WEEK_KEY}))(?!\w)", re.I,
)
_WEEK_FINAL = re.compile(r"(?:last|final|последн\w*|финальн\w*|соңғы)", re.I)
_WEEK_ON_DATE = re.compile(r"\b(?:date|when|какого числа|когда|қай күні|қашан)\b", re.I)


def _weeks(text: str) -> set[str]:
    values = set()
    for match in _WEEK_IDENT.finditer(text):
        token = match["before"] or match["after"]
        match_number = re.match(r"[0-9]+", token)
        if match_number:
            number = int(match_number[0])
            if 1 <= number <= 53:
                values.add(str(number))
            continue
        if _WEEK_FINAL.fullmatch(token):
            values.add("last")
            continue
        for number, ordinal in _WEEK_ORDINALS.items():
            if ordinal.fullmatch(token):
                values.add(str(number))
                break
    return values


def _week_scope(
    quote: _LocatedQuote, wanted: set[str], snapshot: FullSyllabusContext,
) -> tuple[str, ...]:
    if len(wanted) != 1 or _weeks(quote.surrounding) != wanted:
        return ()
    # One authoritatively numbered line or one physically same table row.
    # Never derive a week for a neighboring line/page or undocumented date.
    locators = {snapshot.spans[index].locator.split(",cell:", 1)[0] for index, _, _ in quote.ranges}
    if len(locators) != 1:
        return ()
    clauses = _clauses(quote.text)
    anchored = tuple(clause for clause in clauses if _weeks(clause) == wanted)
    if "\n" in quote.text and len(quote.ranges) > 1 and _weeks(quote.text) == wanted:
        row = next(iter(locators))
        if re.fullmatch(r"table:\d+,row:\d+", row):
            return (*anchored, quote.text.replace("\n", " | "))
    return anchored


def _week_topic(text: str, source: str, wanted: set[str]) -> bool:
    if _weeks(source) != wanted or _flags(source):
        return False
    parts = re.split(r"\s*[:|]\s*", source, maxsplit=1)
    return bool(len(parts) == 2 and _weeks(parts[0]) == wanted
                and not _flags(text) and not _values(parts[1])
                and _topic_key(parts[1]) == _topic_key(_WEEK_IDENT.sub("", text).strip(" :—-")))


def _requested_fields(question: str) -> tuple[frozenset[str], frozenset[str]]:
    labels = _labels(question)
    kinds = set()
    if _ALIASES["deadline"].search(question) or re.search(
        r"\b(?:when|когда|қашан)\b", question, re.I
    ):
        kinds.add("date")
    if _ALIASES["duration"].search(question) or re.search(
        r"\b(?:how long|сколько длится|қанша уақыт)\b", question, re.I
    ):
        kinds.update(("hour", "minute"))
    if _ALIASES["credits"].search(question):
        kinds.update(("ects",) if re.search(r"\bects\b", question, re.I) else ("ects", "credits"))
    if (_ASSESS_PROBE.search(question) or "pass" in _flags(question)) and labels & _ASSESSMENTS:
        if not kinds or re.search(r"\b(?:points?|weight|балл\w*|процент\w*|ұпай\w*)\b|%", question, re.I):
            asks_points = re.search(r"\b(?:points?|marks?|балл\w*|ұпай\w*)\b", question, re.I)
            asks_percent = re.search(r"\b(?:percent\w*|процент\w*|пайыз\w*)\b|%", question, re.I)
            if asks_points and not asks_percent:
                kinds.add("points")
            elif asks_percent and not asks_points:
                kinds.add("percent")
            else:
                kinds.update(("percent", "points"))
    if _BREAKDOWN.search(question) and _OVERVIEW_QUERY.search(question):
        # A combined overview can include qualitative claims and relative
        # deadlines. Each still needs its own proof; verify the table below.
        return frozenset(), frozenset()
    return (labels & _ASSESSMENTS, frozenset(kinds)) if kinds else (frozenset(), frozenset())


# Narrow exception: a generic request to reword one policy, not arbitrary
# extra words that may name a different assignment or explicitly ask a date.
_QUALITATIVE_POLICY_QUESTION = re.compile(
    r"(?:please\s+)?(?:explain|summari[sz]e|translate) (?:the )?"
    r"(?:(?:course|project|lab|assignment|exam|homework) )?"
    r"(?:deadline|duration|credits?)(?: policy| rules| instructions)"
    r"(?: in (?:plain|simple) (?:terms|language|words)| (?:in|into|to) (?:english|russian|kazakh))?"
    r"[.!?]?", re.I,
)


def _qualitative_policy_requested(question: str, allowed_units: frozenset[str]) -> frozenset[str]:
    if not _QUALITATIVE_POLICY_QUESTION.fullmatch(question.strip()):
        return frozenset()
    fields = {
        "deadline": {"date"}, "credits": {"ects", "credits"}, "duration": {"hour", "minute"},
    }
    matching = frozenset(field for field, units in fields.items()
                         if allowed_units <= units and _ALIASES[field].search(question))
    return matching if len(matching) == 1 else frozenset()


# Exact real user intents only. Preserve strict same-source verification
# before this field-completeness check; neither rule authorizes a new quote,
# fixes a bad number/condition, or makes weak source associations valid.
_ATTENDANCE_COMPOUND_RU = "какие правила посещения и есть ли за это баллы"
_MIDTERM_WEEK_RU = "на какой неделе будет мидтерм"
_ATTENDANCE_CREDIT_WORD = re.compile(r"\b(?:points?|marks?|grad(?:e|ing)|балл\w*|оценк\w*)\b", re.I)
_ATTENDANCE_RULE_FLAGS = frozenset({"mandatory","min","max","before","after","exception","optional","negated","penalty","pass"})


def _closed_policy_fields(question: str, texts: list[str], status: Status) -> bool:
    key=_key(question).rstrip(".?!")
    if key==_ATTENDANCE_COMPOUND_RU:
        found=set()
        for text in texts:
            labels=_labels(text)&_ASSESSMENTS
            flags=_flags(text)
            units={unit for _,unit in _values(text) if unit in _MEASUREMENTS}
            if "attendance" not in labels:
                raise _Unsupported(AnswerRejection.SEMANTIC)
            # A 70% required attendance threshold is a rule, never the grade
            # share. A jointly awarded 30 points cannot be assigned solely
            # to attendance. Allow already supported qualitative policy or
            # independent explicit attendance points/percent, no conversion.
            if flags & _ATTENDANCE_RULE_FLAGS:
                if (labels=={"attendance"} and not _values(text) and "negated" in flags
                        and _ATTENDANCE_CREDIT_WORD.search(text)):
                    # Negative grading evidence is not independently an
                    # attendance requirement; don't mark both requested parts.
                    found.add("credit")
                else:
                    found.add("rule")
            elif labels=={"attendance"} and units and units<={"points","percent"}:
                found.add("credit")
            else:
                raise _Unsupported(AnswerRejection.SEMANTIC)
        if status=="grounded" and found!={"rule","credit"}:
            raise _Unsupported(AnswerRejection.SEMANTIC)
        return True
    if key==_MIDTERM_WEEK_RU:
        # Do not answer a week question with a grade percentage or other
        # assessment. No new mapping from two intermediate attestations to
        # a singular midterm is inferred here. The existing proof of an
        # explicit week+midterm association must have already passed.
        for text in texts:
            weeks=_weeks(text)
            if ("midterm" not in _labels(text) or len(weeks)!=1 or "last" in weeks
                    or any(unit not in ("week","number") or number not in weeks for number,unit in _values(text))):
                raise _Unsupported(AnswerRejection.SEMANTIC)
        return True
    return False


def _require_requested_fields(question: str, texts: list[str], status: Status) -> None:
    if _closed_policy_fields(question,texts,status):
        return
    roles, allowed_units = _requested_fields(question)
    if not allowed_units:
        return
    found = set()
    qualitative = _qualitative_policy_requested(question, allowed_units)
    requested_overview = bool(re.search(
        r"\b(?:what is covered|what (?:does|will) (?:the |this )?course cover|course overview|"
        r"о ч[её]м (?:этот|данный) курс|что изучают|что охватывает курс|курс не туралы)\b",
        question, re.I,
    ))
    overview_found = False
    relative_due = bool(_weeks(question) and allowed_units == {"date"} and not _WEEK_ON_DATE.search(question))
    for text in texts:
        labels = _labels(text) & _ASSESSMENTS
        measures = {unit for _, unit in _values(text) if unit in _MEASUREMENTS}
        if not measures and relative_due and _weeks(text) == _weeks(question) and _ALIASES["deadline"].search(text):
            found.update(labels)
            continue
        if not measures and requested_overview and _OVERVIEW_SOURCE.search(text):
            # The claim has already passed same-source, exact-quote validation.
            # An explicitly requested course overview need not contain a grade.
            overview_found = True
            continue
        if (not measures and qualitative & _labels(text) and not _values(text)
                and (not roles or roles & labels)):
            # The claim already passed exact source, qualifier and scope
            # checks. It still has to refer to the policy the student asked for.
            found.update(labels)
            continue
        if not measures or not measures & allowed_units or measures - allowed_units:
            raise _Unsupported(AnswerRejection.SEMANTIC)
        if roles and not labels & roles:
            raise _Unsupported(AnswerRejection.SEMANTIC)
        if measures & {"percent", "points"} and ("pass" in _flags(question)) != ("pass" in _flags(text)):
            raise _Unsupported(AnswerRejection.SEMANTIC)
        if labels - roles and roles and labels & roles != roles:
            raise _Unsupported(AnswerRejection.SEMANTIC)
        found.update(labels)
    if status == "grounded" and (roles - found or requested_overview and not overview_found):
        raise _Unsupported(AnswerRejection.SEMANTIC)


def _field_values(text: str):
    labels = _labels(text)
    assessments = labels & _ASSESSMENTS
    if assessments:
        identity = assessments
    else:
        identity = labels & {"credits", "duration", "deadline"}
    if not identity:
        return
    values = _values(text)
    for kind in {unit for _, unit in values} & _MEASUREMENTS:
        specific = {value for value, unit in values if unit == kind}
        flags = _flags(text)
        if len(specific) == 1 or "denominator" not in flags:
            for value in specific:
                yield (identity, kind, flags), value


def _require_conflicts(status: Status, texts: list[str], snapshot: FullSyllabusContext) -> None:
    # Inspect the whole selected version, not only the model's selected quotes.
    # Distinguish components, measurement units and scope/qualifiers. Unlabeled
    # comparisons, nested subgroups and general prose are not interpreted here.
    selected: dict[tuple, set[str]] = {}
    for text in texts:
        for clause in _clauses(text):
            for key, value in _field_values(clause):
                selected.setdefault(key, set()).add(value)
    if not selected:
        return
    possible: dict[tuple, set[str]] = {}
    for span in snapshot.spans:
        for clause in _clauses(span.excerpt):
            if not any(char.isdecimal() for char in clause):
                continue
            try:
                for key, value in _field_values(clause):
                    if key in selected:
                        possible.setdefault(key, set()).add(value)
            except _Unsupported:
                # An ambiguous date elsewhere is not a fact. Do not use it
                # to infer either a match or a different calendar value.
                continue
    for key, values in possible.items():
        if len(values) > 1 and (status != "conflict" or values - selected[key]):
            raise ValidationError()


_KAZAKH_LETTER = re.compile(r"[ӘәІіҢңҒғҮүҰұҚқӨөҺһ]")
_KAZAKH_WORDS = frozenset(("бойынша", "немесе", "емтихан", "мамыр", "жоба", "және", "тапсыру"))


def _has_translation_language(text: str, locale: Locale) -> bool:
    # A good sentence cannot certify a different-language sentence in the
    # same claim. Numbers alone do not select a language.
    clauses = [clause for clause in _clauses(text) if _WORD.search(clause)]
    return bool(clauses) and all(_translation_clause_language(clause, locale) for clause in clauses)


def _translation_clause_language(clause: str, locale: Locale) -> bool:
    # Conservative script evidence, not a language detector or an entailment
    # check. One borrowed word in the requested script is never sufficient.
    words = _WORD.findall(clause)
    cyrillic = sum(bool(_CYRILLIC.search(word)) for word in words)
    latin = sum(bool(_LATIN.search(word)) for word in words)
    if locale == "en":
        return latin > cyrillic and (not cyrillic or latin >= 2)
    if cyrillic <= latin or (latin and cyrillic < 2):
        return False
    kazakh_words = {word.casefold() for word in words if _KAZAKH_LETTER.search(word)}
    if locale == "kk":
        return bool(kazakh_words and (len(kazakh_words) > 1 or
                                    _KAZAKH_WORDS.intersection(word.casefold() for word in words)))
    return not kazakh_words


def _wrong_script(text: str, locale: Locale) -> bool:
    if locale == "en":
        return bool(_CYRILLIC.search(text) and not _LATIN.search(text))
    return bool(_LATIN.search(text) and not _CYRILLIC.search(text))


def known_prompt_directive(text: str) -> bool:
    """Closed existing active-instruction veto; not a general detector.

    Egress checks may conservatively withhold these directives without
    conflating ordinary syllabus hyperlinks with instructions.
    """
    return bool(re.search(_ACTIVE_PROMPT_DIRECTIVE, normalize("NFKC", text), re.I))


def _safe_quote_for_text(text: str) -> bool:
    return bool(text.strip() and not _ACTIVE.search(text)
                and not any((ord(char) < 32 and char not in "\n\r\t")
                            or 0x7f <= ord(char) <= 0x9f or 0xd800 <= ord(char) <= 0xdfff for char in text))


def _grading_facts(snapshot: FullSyllabusContext):
    sources = [
        {"document_id": str(snapshot.document_id), "chunk_id": str(span.chunk_id),
         "page_or_section": span.locator, "quote": span.excerpt}
        for span in snapshot.spans
    ]
    return grades(list(passages(sources)), False, calculation=False)


def _numeric_table_support(
    clause: str, quotes: tuple[_LocatedQuote, ...], snapshot: FullSyllabusContext, facts
) -> set[int]:
    values, labels = _values(clause), _labels(clause)
    if not values or not labels:
        return set()
    by_chunk = {str(span.chunk_id): index for index, span in enumerate(snapshot.spans)}
    for fact in facts:
        if values != _values(fact.text) or labels != _labels(fact.text):
            continue
        if _numeric_residual(clause) - _numeric_residual(fact.text):
            continue
        if _flags(clause) != _flags(fact.text):
            continue
        relied_on: set[int] = set()
        origin_ok = True
        for passage in fact.evidence:
            for reference in passage.refs:
                index = by_chunk.get(reference.get("chunk_id"))
                if index is None:
                    origin_ok = False
                    break
                excerpt, proof = snapshot.spans[index].excerpt, reference.get("quote", "")
                first = excerpt.find(proof)
                if not proof or first < 0 or excerpt.find(proof, first + 1) >= 0:
                    origin_ok = False
                    break
                matching = {
                    i for i, quote in enumerate(quotes) if _flags(quote.surrounding) == _flags(clause)
                    and any(chunk == index and start <= first and first + len(proof) <= end
                            for chunk, start, end in quote.ranges)
                }
                if not matching:
                    origin_ok = False
                    break
                relied_on.update(matching)
            if not origin_ok:
                break
        if origin_ok and relied_on:
            return relied_on
    return set()


def _require_complete_breakdown(question: str, texts: list[str], grading) -> None:
    if not _BREAKDOWN.search(question):
        return
    expected, complete = grading
    if not complete:
        return
    for item in expected:
        values, labels = set(_values(item.text)), _labels(item.text)
        if not values:
            continue
        if not any(
            values <= set(_values(clause)) and (
                bool(labels and labels == _labels(clause)) or
                not labels and _related(item.text, clause, numeric=True)
            )
            for text in texts for clause in _clauses(text)
        ):
            raise ValidationError()


_EXPLICIT_OVERVIEW_FIELDS = {
    "objective": re.compile(r"\b(?:course objectives?|learning objectives?|learning outcomes?|course aims?)\b", re.I),
    "deadline": re.compile(r"\b(?:deadlines?|submission cutoff|due date)\b", re.I),
    "deliverable": re.compile(r"\b(?:closing deliverable|final deliverable|capstone deliverable)\b", re.I),
}
_OVERVIEW_OBJECTIVE_CLAIM = re.compile(
    r"^(?:course objectives?|learning objectives?|learning outcomes?|course aims?)\s*(?::|\||[—–-])\s*\S+"
    r"|\b(?:this|the) course (?:teaches|introduces|covers|explores)\s+\S+", re.I,
)
_OVERVIEW_DELIVERABLE_CLAIM = re.compile(
    r"^(?:final line:\s*)?(?:(?:closing|final|capstone) deliverable\s*(?::|\||[—–-])\s*"
    r"|(?:the )?capstone (?:project )?(?:is|consists of)\s+)"
    r"(?!due\b|worth\b|required\b|optional\b|graded\b|submitted\b)\S+", re.I,
)


def _concrete_overview_deliverable(text: str) -> bool:
    match = _OVERVIEW_DELIVERABLE_CLAIM.search(text)
    if not match or _flags(text) & {"negated", "pass", "penalty", "bonus", "exception"}:
        return False
    if re.search(r"\b(?:not yet|not specified|to be (?:announced|determined|set|communicated|confirmed)|will be (?:announced|determined|set|communicated|confirmed)|pending|tba|tbd)\b", text, re.I):
        return False
    if {unit for _,unit in _values(text)} & {"percent","points"}:
        return False
    remainder = text[match.end()-1:]
    stripped = _NUMBER.sub(" ", _WEEK_IDENT.sub(" ", _DATE.sub(" ", remainder)))
    return bool(_words(stripped) - {"a","an","the","week","on","in","by","at","and","due"})


def _require_complete_explicit_overview(question: str, texts: list[str], snapshot: FullSyllabusContext) -> None:
    """A grounded compound overview is not complete merely because its facts are true."""
    if not (_OVERVIEW_QUERY.search(question) and _BREAKDOWN.search(question)):
        return
    requested = {name for name, pattern in _EXPLICIT_OVERVIEW_FIELDS.items() if pattern.search(question)}
    if not requested:
        return  # Do not change implicit/general summaries or single-field questions.
    clauses = [part for text in texts for part in _clauses(text)]
    missing = requested.copy()
    for clause in clauses:
        statements = clause.strip("«» ")
        if _OVERVIEW_OBJECTIVE_CLAIM.search(statements):
            missing.discard("objective")
        if (_ALIASES["deadline"].search(statements)
                or re.search(r"\b(?:submitted|submit|deliver) (?:by|on|in)\b", statements, re.I)):
            if any(unit == "date" for _, unit in _values(statements)) or _weeks(statements):
                missing.discard("deadline")
        if _concrete_overview_deliverable(statements):
            missing.discard("deliverable")
    has_grading = any((_labels(clause) & _ASSESSMENTS)
                      and any(unit in ("percent", "points") for _, unit in _values(clause))
                      for clause in clauses)
    weights = _coherent_overview_weights([line.strip() for line in snapshot.full_text.split("\n") if line.strip()],
                                         require_declared_total=False)
    all_known_weights = all(any(_overview_weight_asserted(line,clause) for clause in clauses) for line in weights)
    if missing or not has_grading or not all_known_weights:
        raise _Unsupported(AnswerRejection.SEMANTIC)


_OVERVIEW_ASSESSMENT_HEADER = re.compile(r"^(?:assessment|grading) breakdown\s*:?$", re.I)
_OVERVIEW_ASSESSMENT_ROW = re.compile(r"^([A-Za-z][A-Za-z .-]{0,49})\s*\|\s*([0-9]{1,3})\s*%$")
_OVERVIEW_EXACT_DEADLINE = re.compile(r"^(?:project deadline|submission deadline|submission cutoff)\s*:", re.I)


def _overview_weight_asserted(line: str, claim: str) -> bool:
    # Broad role aliases collapse different projects/labs. Match the actual
    # contiguous row label and value in one already verified assertion.
    name = _key(line.split("|",1)[0].strip())
    return bool(name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", _key(claim))
                and _values(line)==_values(claim) and _labels(line)==_labels(claim))


def _coherent_overview_weights(lines: list[str], *, require_declared_total: bool = True) -> tuple[str,...]:
    headers = [i for i,line in enumerate(lines) if _OVERVIEW_ASSESSMENT_HEADER.fullmatch(line)]
    if len(headers)!=1:
        return ()
    weights: list[tuple[str,int]] = []
    unique_labels: set[str] = set()
    total = None
    for line in lines[headers[0]+1:headers[0]+8]:
        row = _OVERVIEW_ASSESSMENT_ROW.fullmatch(line)
        if not row:
            break
        label, number = row[1].strip(), int(row[2])
        if label.casefold()=="total":
            total=number
            break
        if label.casefold() in unique_labels or not 1<=number<=100 or not (_labels(label) & _ASSESSMENTS):
            return ()
        unique_labels.add(label.casefold())
        weights.append((line,number))
    if (not (total==100 or total is None and not require_declared_total)
            or not 2<=len(weights)<=6 or sum(number for _,number in weights)!=100):
        return ()
    return tuple(line for line,_ in weights)


def _verified_outline_excerpts(question: str, snapshot: FullSyllabusContext, texts: list[str]) -> tuple[str, ...]:
    """Offer only bounded original lines from one unambiguous, explicitly requested outline."""
    if (not _OVERVIEW_QUERY.search(question) or not _BREAKDOWN.search(question)
            or not all(p.search(question) for p in _EXPLICIT_OVERVIEW_FIELDS.values())):
        return ()
    lines = [line.strip() for line in snapshot.full_text.split("\n") if line.strip()]
    objectives = [line for line in lines if _OVERVIEW_OBJECTIVE_CLAIM.search(line)]
    deadlines = [line for line in lines if _OVERVIEW_EXACT_DEADLINE.search(line)
                 and len(_values(line))==1 and _values(line)[0][1]=="date" and not _flags(line)]
    deliverables = [line for line in lines if _concrete_overview_deliverable(line) and not _flags(line)]
    if any(len(found)!=1 for found in (objectives,deadlines,deliverables)):
        return ()
    weights = _coherent_overview_weights(lines)
    if not weights:
        return ()
    verified = [part.strip("«» ") for text in texts for part in _clauses(text)]
    chosen = []
    if not any(_OVERVIEW_OBJECTIVE_CLAIM.search(text) for text in verified):
        chosen.extend(objectives)
    for line in weights:
        if not any(_overview_weight_asserted(line,text) for text in verified):
            chosen.append(line)
    if not any(any(unit=="date" for _,unit in _values(text))
               and (_ALIASES["deadline"].search(text) or re.search(r"\bsubmitted (?:by|on|in)\b",text,re.I))
               for text in verified):
        chosen.extend(deadlines)
    if not any(_concrete_overview_deliverable(text) for text in verified):
        chosen.extend(deliverables)
    if any(not _safe_quote_for_text(line) or len(line)>300 or lines.count(line)!=1 for line in chosen):
        return ()
    return tuple(chosen)


def _conflicts(texts: list[str]) -> bool:
    for index, a in enumerate(texts):
        for b in texts[index + 1:]:
            a_labels, b_labels = _labels(a), _labels(b)
            if not (a_labels and a_labels == b_labels) and len(_words(a) & _words(b)) < 2:
                continue
            if ("negated" in _flags(a)) != ("negated" in _flags(b)):
                return True
            for kind in {unit for _, unit in _values(a)} & {unit for _, unit in _values(b)}:
                a_value = {value for value, unit in _values(a) if unit == kind}
                b_value = {value for value, unit in _values(b) if unit == kind}
                if a_value.isdisjoint(b_value):
                    return True
    return False


_LINE_QUERY = re.compile(
    r"\b(?:(?P<first>first|перв\w*|бірінші)|last|final|последн\w*|соңғы)"
    r"\s+(?:line|строк\w*|жол\w*)\b", re.I,
)


def _line_matches(question: str, quote: _LocatedQuote, snapshot: FullSyllabusContext) -> bool:
    match = _LINE_QUERY.search(question)
    if not match:
        return True
    lines = snapshot.full_text.strip().splitlines()
    return bool(lines and quote.text in lines[0 if match["first"] else -1])


def _verify_claim(
    text: str, quotes: tuple[_LocatedQuote, ...], snapshot: FullSyllabusContext,
    *, locale: Locale, question: str, status: Status, requested_week: set[str], grading,
    explicit_translation: bool = False, translation_excerpt_only: bool = False,
    indexed_literal: bool = False, bound_claim: bool = False,
) -> tuple[str, str, bool]:
    notes = _NOTES[locale]
    if not all(_line_matches(question, quote, snapshot) for quote in quotes):
        raise _Unsupported(AnswerRejection.SEMANTIC)
    explain = question_transform(question) in ("explain", "summarize") and not _LINE_QUERY.search(question)
    definition_term = _requested_definition_term(question) if explain else None
    clauses = _clauses(_PLAIN_LANGUAGE_LEAD.sub("", text, count=1) if explain else text)
    if not clauses:
        raise ValidationError()
    render_text = text
    exact_original = any(_key(text) == _key(quote.text) for quote in quotes)
    different_script = _wrong_script(text, locale)
    numeric_values = _values(text)
    week_heading_only = requested_week and exact_original and all(
        unit in ("week", "number") and number in requested_week for number, unit in numeric_values
    )
    if different_script and numeric_values and not week_heading_only and not translation_excerpt_only:
        # Exact foreign-language grading rows remain visible in their
        # citations, but are not accepted as the answer assertion.
        raise _Unsupported(AnswerRejection.SEMANTIC)
    if requested_week and _weeks(text) and _weeks(text) != requested_week:
        raise _Unsupported(AnswerRejection.SEMANTIC)
    week_scopes = tuple(_week_scope(quote, requested_week, snapshot) for quote in quotes)
    if requested_week and not any(week_scopes):
        raise _Unsupported(AnswerRejection.SEMANTIC)

    if bound_claim and not different_script and all(
            not _flags(q.surrounding) or (
                _flags(q.surrounding) == {"mandatory"} and q.text == q.surrounding.strip()
            ) for q in quotes):
        # This packet already matched each complete quoted row against
        # one assertion. Do not pool its values across different labels.
        return text, text, True
    quote_fallback = False
    if (
        status in ("grounded", "partial") and not explicit_translation
        and not requested_week and not _values(text) and not exact_original and _OVERVIEW_QUERY.search(question)
        and not (len(quotes) == 1 and _topic_matches(text, quotes[0].text))
        and all(_OVERVIEW_SOURCE.search(quote.surrounding) and _safe_quote_for_text(quote.text)
                and not _values(quote.text) for quote in quotes)
    ):
        # Never display an unverified paraphrase. Show visibly original
        # source excerpts, limited to descriptions/objectives, instead.
        quote_fallback = True
        text = " ".join("«" + quote.text + "»" for quote in quotes)
        render_text = notes["overview"] + ": " + text
    elif different_script and (exact_original or (
        requested_week and any(_week_topic(text, source, requested_week)
                               for scopes in week_scopes for source in scopes)
    )):
        render_text = notes["quote"] + ": «" + text + "»"

    relied_on = set(range(len(quotes))) if quote_fallback else set()
    for clause in () if quote_fallback else clauses:
        if requested_week:
            local = {
                i for i, (quote, scopes) in enumerate(zip(quotes, week_scopes))
                if any(
                    _supported(clause, (_LocatedQuote(source, quote.surrounding, quote.ranges),))
                    or _week_topic(clause, source, requested_week)
                    for source in scopes
                )
            }
        else:
            local = {i for i, quote in enumerate(quotes) if _supported(clause, (quote,), definition_term=definition_term)}
        if not local and not requested_week and _values(clause) and len(quotes) > 1:
            if grading is None:
                grading = _grading_facts(snapshot)
            local = _numeric_table_support(clause, quotes, snapshot, grading[0])
        if not local:
            # This labels the evidence class, not a definitive diagnosis of
            # which number, unit, scope or qualifier caused the rejection.
            reason = AnswerRejection.NUMERIC_DATE if _values(clause) else AnswerRejection.SEMANTIC
            raise _Unsupported(reason)
        relied_on.update(local)
    if len(relied_on) != len(quotes):
        raise ValidationError()

    # A literal from a fully matched set of independently pinned local
    # rows already has a subject/property binding. Applying the union of
    # all requested fields to each row can drop one side of a compound.
    # Quote safety, language, support above and whole-answer conflict and
    # completeness checks below remain mandatory.
    if not indexed_literal:
        _require_requested_fields(question, [text], "partial")
    return text, render_text, not quote_fallback and not different_script


def _relevant_excerpt(
    question: str, quotes: tuple[_LocatedQuote, ...], snapshot: FullSyllabusContext,
) -> str | None:
    """Only substitute an intact, unambiguous line responsive to the question."""
    if len(quotes) != 1:
        return None
    quote, = quotes
    source = quote.text.strip()
    if (not source or source != quote.surrounding.strip() or "\n" in source
            or _flags(source) or not _line_matches(question, quote, snapshot)):
        return None
    if _weeks(question) and _weeks(source) != _weeks(question):
        return None
    roles, units = _requested_fields(question)
    explicit = _LINE_QUERY.search(question)
    if explicit:
        # A question about an unrelated subject on the same line is not
        # permission to display it as the answer.
        terms = _words(_LINE_QUERY.sub("", question)) - {"what", "does", "say", "что", "сказано"}
        if terms and not terms & _words(source):
            return None
    elif not (roles and units) and not (_BREAKDOWN.search(question) and _labels(source) & _ASSESSMENTS):
        return None
    try:
        values = _values(source)
        if not values or len(_labels(source) & _ASSESSMENTS) > 1:
            return None
        _require_requested_fields(question, [source], "partial")
    except _Unsupported:
        return None
    return source


def _delivery_claims(
    content: str, snapshot: FullSyllabusContext, *, allow_compact_quote_overflow: bool = False,
    allow_extended_cf_overflow: bool = False,
) -> tuple[_Answer, AnswerSchemaDetail | None]:
    """Validate strict JSON first; permit only the narrow bounded delivery recoveries.

    Ordinary delivery can discard an entire incomplete item, never repair its
    evidence. Compact Cloudflare alone can retain up to six exact quotes in a
    claim; all other schema bounds, keys, types and provenance remain strict.
    The same compact lane can inspect at most 24 complete claims before
    choosing at most twelve verified assertions to deliver. No truncation of
    an item's evidence, and no combination of recoveries.
    """
    data = _decode_json(content)
    if allow_extended_cf_overflow is True:
        # The independent CF complete-response normalizer can remove
        # malformed/duplicated rows, so even <=12 survivors need the
        # same all-items conflict-aware overflow loop. This flag never
        # changes the advertised or any default decoder contract.
        detail = AnswerSchemaDetail.CLAIMS_LONG
        if (allow_compact_quote_overflow is not True or snapshot.coverage != "manifest_verified"
                or type(data) is not dict or data.get("status") != "partial"):
            raise ValidationError(AnswerRejection.SCHEMA, schema_detail=detail)
        try:
            extended = _ExtendedCFClaimOverflowAnswer.model_validate(data)
            if sum(len(item.quotes) for item in extended.claims) > _MAX_EXTENDED_CF_QUOTES:
                raise ValueError()
        except (PydanticValidationError, ValueError, RecursionError):
            raise ValidationError(AnswerRejection.SCHEMA, schema_detail=detail) from None
        return extended, detail
    try:
        return _strict_answer(data), None
    except ValidationError as exc:
        detail = exc.schema_detail
        if (detail is AnswerSchemaDetail.CLAIMS_LONG
                and allow_compact_quote_overflow is True and snapshot.coverage == "manifest_verified"
                and type(data) is dict and data.get("status") in ("grounded", "partial")):
            try:
                # Validate the *entire* bounded object before looking at any
                # prefix. A malicious/malformed tail cannot bypass validation.
                return _CompactClaimOverflowAnswer.model_validate(data), detail
            except (PydanticValidationError, ValueError, RecursionError):
                raise exc from None
        if (detail is AnswerSchemaDetail.QUOTES_LONG
                and allow_compact_quote_overflow is True and snapshot.coverage == "manifest_verified"
                and type(data) is dict and data.get("status") in ("grounded", "partial")):
            try:
                # All original items, including every overflow quote, must
                # pass the same strict schema except for this one count.
                # The normal evidence loop below locates and verifies every
                # quote; a useful claim needing four citations is not chopped.
                recovered = _CompactOverflowAnswer.model_validate(data)
            except (PydanticValidationError, ValueError, RecursionError):
                raise exc from None
            return recovered, detail
        if (detail not in (AnswerSchemaDetail.TEXT_EMPTY, AnswerSchemaDetail.QUOTES_EMPTY,
                           AnswerSchemaDetail.QUOTE_EMPTY)
                or type(data) is not dict or data.get("status") not in ("grounded", "partial")
                or type(data.get("claims")) is not list or not 2 <= len(data["claims"]) <= 12):
            raise
        keep = []
        starts = [span.start for span in snapshot.spans]
        for item in data["claims"]:
            # Pydantic may have found more errors after the first. Validate
            # each discarded row independently, including all nonempty quotes.
            if type(item) is not dict or item.keys() != {"text", "quotes"}:
                raise
            text, quotes = item["text"], item["quotes"]
            if (type(text) is not str or len(text) > 650 or type(quotes) is not list
                    or len(quotes) > 3 or any(type(q) is not str or len(q) > 450 for q in quotes)):
                raise
            if text and quotes and all(quotes):
                keep.append(item)
                continue
            if (text and (not _safe_quote_for_text(text) or any(ord(c) < 32 for c in text))
                    or len(set(quotes)) != len(quotes)):
                raise
            for quote in quotes:
                if quote:
                    _locate(quote, snapshot, starts)
        if not keep:
            raise
        # The original status, note and unknown keys are still checked.
        return _strict_answer({**data, "claims": keep}), detail


def _validate(
    content: str,
    snapshot: FullSyllabusContext,
    *,
    locale: Locale,
    question: str,
    delivery: bool,
    allow_compact_quote_overflow: bool = False,
    allow_extended_cf_overflow: bool = False,
    compact_rows: tuple[str, ...] = (), allow_row_binding: bool = False,
) -> ValidatedAnswer:
    """Return only verified text and stable citation offsets; ignore all model notes."""
    if locale not in _NOTES:
        raise ValidationError()
    result, dropped = (_delivery_claims(content, snapshot,
                                        allow_compact_quote_overflow=allow_compact_quote_overflow,
                                        allow_extended_cf_overflow=allow_extended_cf_overflow)
                       if delivery else (_decode(content), None))
    if result.note.strip() and not _safe_quote_for_text(result.note):
        raise ValidationError()
    notes = _NOTES[locale]
    if result.status in ("missing", "clarify", "social"):
        if result.claims:
            raise ValidationError()
        return ValidatedAnswer(result.status, "insufficient", notes[result.status], ())
    if not result.claims:
        raise ValidationError()

    # Standalone tolerance only for the server-admitted compact CF lane, not
    # combined with incomplete/overflow schema recovery, conflicts or legacy text.
    layout = (_CompactLayout(snapshot.full_text) if delivery and allow_compact_quote_overflow is True
              and snapshot.coverage == "manifest_verified" and dropped is None
              and result.status in ("grounded", "partial") else None)
    starts = [span.start for span in snapshot.spans]
    merged: dict[int, tuple[int, int]] = {}
    rendered: list[str] = []
    texts: list[str] = []
    seen_claims: set[str] = set()
    ordinals: dict[int, int] = {}
    grading = _grading_facts(snapshot) if _BREAKDOWN.search(question) else None
    requested_week = _weeks(question)
    if len(requested_week) > 1:
        raise ValidationError()  # Multi-week aggregation is not inferred.
    withheld = AnswerRejection.SCHEMA if dropped else None
    claim_overflow = dropped is AnswerSchemaDetail.CLAIMS_LONG
    overflow_verified_texts: list[str] = []
    overflow_verified_clauses: list[str] = []
    overflow_missing = AnswerRejection.SEMANTIC
    verified = False
    verified_provider_assertion = False
    translation = explicit_translation_locale(question)
    binding = ()
    if (delivery and allow_row_binding and dropped is None and not requested_week
            and result.status in ("grounded", "partial") and not translation
            and not _LINE_QUERY.search(question)
            and not any(_wrong_script(c.text, locale) for c in result.claims)):
        from .claim_binding import bind, requested
        try:
            candidate = bind(result.claims, snapshot)
            if candidate and requested(candidate, question, snapshot):
                binding = candidate
        except _Unsupported:
            binding = ()
    indexed_literal = bool(
        delivery and compact_rows and snapshot.coverage == "manifest_verified"
        and result.status in ("partial", "grounded") and dropped is None
        and translation is None and not requested_week and not question_transform(question)
        and len(compact_rows) == len(result.claims)
        and set(compact_rows) == {claim.text for claim in result.claims}
        and all(tuple(claim.quotes) == (claim.text,) for claim in result.claims)
    )
    for claim in result.claims:
        text = claim.text.strip()
        if not _safe_quote_for_text(text) or any(ord(char) < 32 for char in text):
            raise ValidationError()
        if _key(text) in seen_claims or len(set(claim.quotes)) != len(claim.quotes):
            raise ValidationError()
        seen_claims.add(_key(text))

        try:
            quotes = tuple(_locate(quote, snapshot, starts, layout=layout) for quote in claim.quotes)
            if len({q.text for q in quotes}) != len(quotes):
                raise _LocationFailure(QuoteDetail.AMBIGUOUS)
        except _LocationFailure as exc:
            raise ValidationError(AnswerRejection.QUOTE, quote_detail=exc.detail) from None
        # Check provenance and safety for every claim, even those dropped
        # later. Do not allocate citation ordinals until the fact survives.
        if claim_overflow:
            # The eventual citation spans the min/max offsets within a chunk.
            # Check this even for malformed-evidence or over-cap tail claims:
            # disjoint safe quotes cannot hide active intervening instructions.
            per_item: dict[int, tuple[int, int]] = {}
            for quote in quotes:
                for i, start, end in quote.ranges:
                    a,b = per_item.get(i, (start,end))
                    per_item[i] = (min(start,a),max(end,b))
            if any(not _safe_quote_for_text(snapshot.spans[i].excerpt[a:b])
                   for i,(a,b) in per_item.items()):
                raise ValidationError(AnswerRejection.QUOTE, quote_detail=QuoteDetail.MERGED)
        wrong_translation = translation is not None and not _has_translation_language(text, translation)
        excerpt_only = wrong_translation and delivery and result.status != "conflict"
        try:
            if wrong_translation and not excerpt_only:
                raise _Unsupported(AnswerRejection.SEMANTIC)
            text, render_text, assertion_verified = _verify_claim(
                text, quotes, snapshot, locale=locale, question=question,
                status=result.status, requested_week=requested_week, grading=grading,
                explicit_translation=translation is not None, translation_excerpt_only=excerpt_only,
                indexed_literal=indexed_literal, bound_claim=bool(binding),
            )
        except _Unsupported as exc:
            if result.status == "conflict":
                raise  # Never show only one side of a reported conflict.
            if claim_overflow:
                # Only verified assertions can survive this exceptional count
                # recovery. Never publish the unsupported provider text or
                # infer it from a convenient substring.
                overflow_missing = exc.reason
                continue
            withheld = exc.reason
            excerpt = _relevant_excerpt(question, quotes, snapshot) if delivery else None
            if (not excerpt and allow_row_binding and exc.reason is AnswerRejection.SEMANTIC
                    and len(quotes) == 1 and not requested_week
                    and dropped is None and not translation and not _flags(text) and not any(c.isdigit() for c in text)
                    and quotes[0].text == quotes[0].surrounding.strip()):
                # Do not display doubtful qualitative paraphrases. A
                # complete requested source field may stand as an excerpt.
                from .claim_binding import inventory, requested
                fact = inventory(snapshot).get(quotes[0].text)
                if (fact and fact.kind in ("objective", "overview")
                        and requested((fact,), question, snapshot)
                        and _line_matches(question, quotes[0], snapshot)):
                    excerpt = fact.row
            if not excerpt:
                continue
            text = excerpt
            render_text = notes["quote"] + ": «" + excerpt + "»"
        except ValidationError as exc:
            # Every pointer was located and merged-range checked above.
            # An independent assertion with extraneous (safe but unused)
            # evidence may be omitted, never published with only a convenient
            # subset of its pointers. No new treatment of unsafe locations,
            # malformed schema, or conflict states.
            if claim_overflow and allow_extended_cf_overflow is True and exc.reason is AnswerRejection.DEFAULT:
                overflow_missing = AnswerRejection.SEMANTIC
                continue
            raise
        else:
            if (dropped is AnswerSchemaDetail.QUOTES_LONG and len(claim.quotes) > 3
                    and (excerpt_only or not assertion_verified)):
                # A surplus quote shape is not permission to publish a loose
                # overview or substitute original-language excerpts. Keep only
                # positive provider assertions with every quoted fact proven.
                continue
            if claim_overflow:
                # Exact source equality alone cannot prove relevance to
                # the user's question. The extended count recovery retains
                # only positively verified provider assertions, never a
                # foreign-language or overview source substitute. If no
                # assertion survives, independently proved local evidence
                # may be considered by the publication caller.
                if excerpt_only or not assertion_verified:
                    continue
                new_clauses = _clauses(text)
                if len(overflow_verified_clauses) + len(new_clauses) > _MAX_COMPACT_VERIFIED_CLAUSES:
                    # Never silently truncate conflict evidence to fit a
                    # computational bound. Fail closed before publication.
                    raise ValidationError(AnswerRejection.SCHEMA, schema_detail=AnswerSchemaDetail.LIMIT)
                overflow_verified_clauses.extend(new_clauses)
                overflow_verified_texts.append(text)
                # Still verify every tail claim, including conflict evidence
                # and quote provenance, even when the rendering cap is met.
                if len(texts) >= _MAX_PUBLISHED_CLAIMS:
                    continue
            if excerpt_only:
                # The claim and citations passed the same-source proof, but
                # the requested language did not. Publish only cited originals.
                withheld = AnswerRejection.SEMANTIC
                originals = " ".join("«" + quote.text + "»" for quote in quotes)
                render_text = notes["quote"] + ": " + originals
            else:
                verified = True
                verified_provider_assertion = verified_provider_assertion or assertion_verified

        if claim_overflow:
            # Stage a whole item; never drop part of its citation set. The
            # normal citation identity/offset/digest checks still apply.
            new_spans = {i for q in quotes for i, _, _ in q.ranges} - merged.keys()
            if len(merged) + len(new_spans) > MAX_CITATIONS:
                continue
            item_merged, item_ordinals = merged.copy(), ordinals.copy()
        else:
            item_merged, item_ordinals = merged, ordinals
        used: set[int] = set()
        for quote in quotes:
            for span_index, start, end in quote.ranges:
                if span_index not in item_merged:
                    if len(item_merged) == MAX_CITATIONS:
                        raise ValidationError()
                    item_merged[span_index] = (start, end)
                    item_ordinals[span_index] = len(item_ordinals) + 1
                else:
                    old_start, old_end = item_merged[span_index]
                    item_merged[span_index] = min(old_start, start), max(old_end, end)
                used.add(item_ordinals[span_index])
        line = render_text + " " + "".join(f"[{index}]" for index in sorted(used))
        if claim_overflow:
            # The incomplete-result notice must fit too. Merging must never
            # hide unsafe intervening text inside an expanded citation.
            if any(not _safe_quote_for_text(snapshot.spans[i].excerpt[start:end])
                   for i, (start,end) in item_merged.items()):
                raise ValidationError(AnswerRejection.QUOTE, quote_detail=QuoteDetail.MERGED)
            if len("\n".join([*rendered, line, notes["partial"]])) > 12_000:
                continue
            merged, ordinals = item_merged, item_ordinals
        texts.append(text)
        rendered.append(line)

    if claim_overflow:
        # No conflict may be hidden by output selection. The complete
        # authorized source is checked against *all* positive assertions.
        _require_conflicts("partial", overflow_verified_texts, snapshot)
        # The existing whole-source numeric/qualifier check does not detect
        # positive versus explicitly negated prose or exclusive
        # mandatory/optional policies. Apply the existing pair comparability
        # predicate only to these opposed proof flags, not arbitrary distinct
        # numerical values in unrelated rows.
        # A later conflicting side must not vanish behind the output cap.
        # The <=96 verified-clause cap gives at most 4,560 pairs, and
        # regex work is linear in that count rather than repeated per pair.
        clauses = [(_flags(c), _labels(c), _words(c))
                   for c in overflow_verified_clauses]
        for index,(flags_a, labels_a, words_a) in enumerate(clauses):
            for flags_b, labels_b, words_b in clauses[index+1:]:
                opposing_negation = ("negated" in flags_a) != ("negated" in flags_b)
                opposing_obligation = (
                    (flags_a & {"mandatory","optional"}) == {"mandatory"}
                    and (flags_b & {"mandatory","optional"}) == {"optional"}
                    or (flags_a & {"mandatory","optional"}) == {"optional"}
                    and (flags_b & {"mandatory","optional"}) == {"mandatory"}
                )
                if not (opposing_negation or opposing_obligation):
                    continue
                # Exactly the existing _conflicts comparability predicate,
                # not a new general-purpose claim similarity measure.
                if (labels_a and labels_a == labels_b) or len(words_a & words_b) >= 2:
                    raise ValidationError()
        if not texts:
            # Well-formed, bounded, structurally safe overflow with all
            # citations located but no publishable assertion. Return the
            # existing local missing template: the checked metered CF path
            # may independently prove local exact excerpts, never re-send.
            return ValidatedAnswer("missing", "insufficient", notes["missing"], (), overflow_missing)
    if dropped and (not verified or (dropped is AnswerSchemaDetail.QUOTES_LONG
                                     and not verified_provider_assertion)):
        raise ValidationError(AnswerRejection.SCHEMA, schema_detail=dropped)
    if not texts:
        if delivery:
            return ValidatedAnswer("missing", "insufficient", notes["missing"], (), withheld)
        raise _Unsupported(withheld or AnswerRejection.SEMANTIC)

    status = "partial" if withheld else result.status
    if binding:
        _require_conflicts(status, [fact.row for fact in binding], snapshot)
    _require_conflicts(status, texts, snapshot)
    if status == "conflict" and not _conflicts(texts):
        raise ValidationError()
    try:
        if not binding:
            _require_requested_fields(question, texts, status)
        if grading and status != "partial":
            _require_complete_breakdown(question, texts, grading)
        if status == "grounded" and locale=="en":
            _require_complete_explicit_overview(question, texts, snapshot)
    except ValidationError:
        # A known incomplete table must not be presented as complete.
        if not delivery or status == "conflict":
            raise
        status, withheld = "partial", AnswerRejection.SEMANTIC
    if status == "partial":
        supplemental = []
        # An exact source excerpt is not a repaired provider assertion. For
        # an already accepted incomplete item, require proof of the entire
        # selected PDF and at least one independently verified surviving
        # claim before offering the same bounded source-only supplement.
        # All other shape errors still leave before this branch.
        recovered_pdf = (dropped in (AnswerSchemaDetail.TEXT_EMPTY, AnswerSchemaDetail.QUOTES_EMPTY,
                                     AnswerSchemaDetail.QUOTE_EMPTY)
                         and verified_provider_assertion and snapshot.coverage == "manifest_verified"
                         and snapshot.extraction_proof is not None)
        if delivery and verified and (dropped is None or recovered_pdf) and locale=="en" and not requested_week:
            try:
                excerpts = _verified_outline_excerpts(question,snapshot,texts)
                _require_conflicts("partial", texts + list(excerpts), snapshot)
            except ValidationError:
                # A questionable source hint must not discard already verified claims.
                excerpts = ()
            for line in excerpts:
                try:
                    quote = _locate(line,snapshot,starts)
                    _, render, _ = _verify_claim(line,(quote,),snapshot,locale=locale,question=question,
                                              status="partial",requested_week=requested_week,grading=grading)
                except ValidationError:
                    supplemental = []
                    break
                supplemental.append((line,render,quote))
        added = False
        if supplemental:
            # Stage the excerpts atomically. Widening a same-chunk citation
            # can include unsafe intervening text; that must not discard
            # an already verified answer or change its original citations.
            merged_candidate, ordinals_candidate = merged.copy(), ordinals.copy()
            rendered_candidate = rendered + ["The AI reply was incomplete. Additional exact excerpts from the syllabus:"]
            for line,_,quote in supplemental:
                used: set[int] = set()
                for span_index,start,end in quote.ranges:
                    if span_index not in merged_candidate:
                        ordinals_candidate[span_index] = len(ordinals_candidate)+1
                        merged_candidate[span_index]=(start,end)
                    else:
                        a,b=merged_candidate[span_index]
                        merged_candidate[span_index]=(min(a,start),max(b,end))
                    used.add(ordinals_candidate[span_index])
                rendered_candidate.append("«"+line+"» "+"".join(f"[{i}]" for i in sorted(used)))
            if (len(merged_candidate)<=MAX_CITATIONS and len("\n".join(rendered_candidate))<=12_000
                    and all(_safe_quote_for_text(snapshot.spans[i].excerpt[start:end])
                            for i,(start,end) in merged_candidate.items())):
                merged, ordinals, rendered = merged_candidate, ordinals_candidate, rendered_candidate
                added = True
        if not added:
            rendered.append(notes["partial"])
    if status == "conflict":
        rendered.insert(0, notes["conflict"])

    citations = []
    for index, (start, end) in merged.items():
        span = snapshot.spans[index]
        exact = span.excerpt[start:end]
        if not _safe_quote_for_text(exact):
            raise ValidationError(AnswerRejection.QUOTE, quote_detail=QuoteDetail.MERGED)
        digest = sha256((span.locator + "\x00" + exact).encode()).hexdigest()
        citations.append(Citation(span.chunk_id, span.locator, start, end, digest))
    body = "\n".join(rendered)
    if len(body) > 12_000:
        raise ValidationError()
    return ValidatedAnswer(status, "grounded", body, tuple(citations), withheld)


def validate_answer(
    content: str, snapshot: FullSyllabusContext, *, locale: Locale, question: str = "",
) -> ValidatedAnswer:
    """Strict evidence check for offline QA. Reject an entirely unsupported answer."""
    return _validate(content, snapshot, locale=locale, question=question, delivery=False)


# Recovery is not another general-purpose relevance classifier. The only
# structured requests here are these explicit closed field combinations.
_FINAL_PERCENT = (frozenset(("final",)), "percent")
_PROJECT_DATE = (frozenset(("project",)), "date")
_FOCUSED_FIELDS = {
    "what is the final exam weight": (_FINAL_PERCENT,),
    "what is the final exam weight and the project deadline": (_FINAL_PERCENT, _PROJECT_DATE),
    "какой процент оценки составляет итоговый экзамен и когда дедлайн проекта": (_FINAL_PERCENT, _PROJECT_DATE),
    "қорытынды емтиханның үлесі (%) қандай және жоба мерзімі қашан": (_FINAL_PERCENT, _PROJECT_DATE),
}
_FOCUSED_SOURCE_FRAMES = {
    _FINAL_PERCENT: re.compile(
        r"(?:the )?final exam(?:ination)?(?: (?:is worth|accounts for|counts for)|\s*[|:—–-])"
        r"\s*@(?: of (?:the )?(?:final )?grade)?\.?"
    ),
    _PROJECT_DATE: re.compile(r"(?:the )?project deadline(?: is|\s*[|:—–-])\s*@\.?"),
}
_FOCUSED_OUTLINE = (
    "please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable"
)


# These are scope vetoes, not new ways to prove a fact. Apply them only to
# the exceptional one-line recovery, never to normal verified answers.
_FOCUSED_SCOPE_VETO = re.compile(
    r"\b(?:"
    r"(?:old|prior|previous|earlier|former|outdated|superseded|obsolete|archived|draft)"
    r"[\s‐‑–—-]+(?:(?:course|subject)\s+)?(?:syllab\w*|version|edition|policy|weight)|"
    r"archive\s+only|for (?:example|illustration|reference)\b|illustrative|sample\s+(?:syllab\w*|weight|only)|"
    r"unless|except|however|instead|otherwise|subject to|conditional on|only (?:if|when|for)|"
    r"for [^.?!;]{1,64}\bonly|appl(?:ies|icable) only|valid (?:until|through)|"
    r"not (?:applicable|current|in force)|do not use|"
    r"предыдущ\w*|устаревш\w*|архивн\w*|черновик\w*|для примера|"
    r"за исключени\w*|только (?:если|для|при|в случае)|в противном случае|вместо|"
    r"алдыңғы нұсқа\w*|бұрынғы нұсқа\w*|ескірген|мұрағат\w*|үлгі ретінде|"
    r"тек|үшін ғана|қолданылмайды|орнына"
    r")\b|^(?:archived|archive|draft|example|sample|obsolete|черновик|архив)$",
    re.I,
)


# A complete transcript does not preserve trustworthy section boundaries.
# A distant, explicitly stale syllabus heading makes exceptional recovery
# unsafe anywhere in this source. This is not a search for arbitrary words
# such as 'draft', 'archive' or 'example' in the body or student question.
_FOCUSED_STALE_EN = r"(?:old|prior|previous|earlier|former|outdated|superseded|obsolete|archived|draft)"
_FOCUSED_STALE_HEADER = re.compile(
    r"^(?:[#>*-]{1,6}\s*)?"
    r"(?:(?:appendix|section|приложение|раздел|қосымша|бөлім)"
    r"(?:\s+[\w.-]{1,8})?\s*[:.)—–-]\s*)?"
    r"(?:"
    rf"{_FOCUSED_STALE_EN}[\s‐‑–—-]+(?:(?:course|subject)\s+)?syllabus(?: (?:version|edition))?|"
    rf"{_FOCUSED_STALE_EN} (?:version|edition) of (?:the )?(?:course )?syllabus|"
    rf"(?:course )?syllabus(?: (?:version|edition))?\s*[:(—–-]\s*{_FOCUSED_STALE_EN}|"
    r"(?:предыдущ(?:ая|ий)|прошл(?:ая|ый)|устаревш(?:ая|ий)|архивн(?:ая|ый)|чернов(?:ая|ой)) "
    r"(?:(?:версия|редакция) )?(?:силлабус(?:а)?|программ[аы] курса)|"
    r"черновик (?:силлабуса|программы курса)|"
    r"(?:силлабус|программа курса)\s*[:(—–-]\s*(?:архив|черновик|предыдущая (?:версия|редакция))|"
    r"(?:алдыңғы|бұрынғы|ескірген|мұрағаттағы) силлабус|"
    r"силлабустың (?:(?:алдыңғы|бұрынғы|ескірген|мұрағаттағы) нұсқасы|жобасы)|"
    r"силлабус\s*[:(—–-]\s*(?:мұрағат|жоба)"
    r")(?=\s*(?:$|[,.;:()\[\]—–*-]))"
)
# Normalization is for a veto only; quotations/citation bytes are untouched.
_FOCUSED_HEADING_FORMAT = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")


def _focused_stale_section(full_text: str) -> bool:
    previous = ""
    for raw in full_text.splitlines():
        # A closed heading grammar needs only the bounded line prefix;
        # the actual question, provider claim and unrelated body are not scanned as headings.
        line = _key(_FOCUSED_HEADING_FORMAT.sub("", normalize("NFKC", raw.lstrip()[:160])))
        if not line:
            continue
        if (_FOCUSED_STALE_HEADER.match(line)
                or (previous and _FOCUSED_STALE_HEADER.match(previous + " " + line))):
            return True
        previous = line
    return False


def _focused_neighbors_clear(snapshot: FullSyllabusContext, index: int, start: int, end: int, *,
                             following_limit: int | None = None) -> bool:
    """Read exact stored neighbors on each side, including across chunk boundaries."""
    full = snapshot.full_text
    span = snapshot.spans[index]
    first, last = span.start + start, span.start + end
    line_start = full.rfind("\n", 0, first) + 1
    line_end = full.find("\n", last)
    if line_end < 0:
        line_end = len(full)
    if full[line_start:line_end].strip() != full[first:last]:
        return False  # The span's visible line fragment is not the full stored line.

    # A caller may supply an independently established standalone forward
    # section boundary, never a truncated current line or preceding bound.
    if following_limit is not None and (not line_end<following_limit<=len(full)
            or full[following_limit-1]!="\n"):
        return False
    upper=len(full) if following_limit is None else following_limit
    before, cursor = [], line_start - 1
    while cursor >= 0 and len(before) < 2:
        prior = full.rfind("\n", 0, cursor)
        line = full[prior + 1:cursor]
        if line.strip():
            before.append(line)
        cursor = prior
    after, cursor = [], line_end + 1
    while cursor < upper and len(after) < 2:
        following = full.find("\n", cursor)
        if following < 0:
            following = len(full)
        if following > upper:
            return False  # never truncate a physical neighbor
        line = full[cursor:following]
        if line.strip():
            after.append(line)
        cursor = following + 1

    for lines in (before[::-1], after):
        # Check both individual lines and joined neighbors: extraction may
        # wrap "Only" / "if" or a heading at the storage/chunk boundary.
        if any(not _safe_quote_for_text(line) or re.search(r"[\u200b-\u200f\u2028\u2029\u2060\ufeff]", line)
               for line in lines):
            return False
        normalized = [_key(normalize("NFKC", line)) for line in lines]
        joined = " ".join(normalized)
        if any(_FOCUSED_SCOPE_VETO.search(text) for text in (*normalized, joined)):
            return False
        if _flags(joined) & {"exception", "negated", "optional"}:
            return False
    return True


# A local overview can quote one explicitly labeled, current syllabus line.
# This is source text, not an inferred scope, model claim, or translation.
_LOCAL_OVERVIEW_LABEL = (
    r"(?:(?P<description>course (?:description|overview)|описание (?:курса|дисциплины)|"
    r"(?:пәннің|курстың) сипаттамасы)|"
    r"(?P<outcomes>(?:course |learning )?outcomes?|результаты обучения|оқу нәтижелері)|"
    r"(?P<aims>(?:course |learning )?(?:objectives?|aims?(?: and objectives?)?)|"
    r"цел[ьи] (?:курса|дисциплины)|(?:пәннің|курстың) мақсаты|оқу мақсаты))"
)
# New literal rescue deliberately excludes bare/lesson-level Objectives,
# Outcomes and Learning Objectives. Only explicitly course-level labels can
# be positively scoped without a hierarchy-aware document parser.
_LOCAL_COURSE_LEVEL_LABEL = (
    r"(?:course (?:objectives?|aims?|description|overview|outcomes?)|"
    r"(?:цел[ьи]|описание) (?:курса|дисциплины)|"
    r"(?:пәннің|курстың) (?:мақсаты|сипаттамасы))"
)
_LOCAL_COURSE_LEVEL_HEADING = re.compile(
    rf"^{_LOCAL_COURSE_LEVEL_LABEL}[ \t]*(?::|[–—]|$)", re.I,
)
_LOCAL_OVERVIEW_HEADING = re.compile(
    rf"^{_LOCAL_COURSE_LEVEL_LABEL}[ \t]*(?::|[–—])[ \t]*(?P<body>\S.{{12,}})$", re.I,
)
_LOCAL_SYLLABUS_ROOT = re.compile(r"^(?:syllabus|course syllabus|силлабус|программа курса|пән силлабусы)\s*[:.]?$", re.I)
_LOCAL_OVERVIEW_SCOPE_LABEL = re.compile(
    rf"^{_LOCAL_OVERVIEW_LABEL}[ \t]*(?::|[–—]|$)", re.I,
)
_LOCAL_OVERVIEW_TITLE = re.compile(
    r"^(?:discipline|course(?: title| name)?|дисциплина|курс|название (?:курса|дисциплины|предмета)|"
    r"(?:пәннің|курстың|пән|курс) атауы|пән)[ \t]*[:|–—-][ \t]*(?P<title>.*)$", re.I,
)
_LOCAL_OVERVIEW_COURSE_CODE = re.compile(
    r"^(?:course code|subject code|discipline code|код (?:курса|дисциплины)|пән коды)"
    r"[ \t]*[:|–—-][ \t]*(?P<code>\S.*)$", re.I,
)
# A flattened transcript cannot prove that a heading inside any subordinate
# section describes the course rather than an assignment, module or example.
# Do not enumerate punctuation/identifier variants: a word boundary suffices,
# and no later heading or citation may reopen this initial course-level scope.
_LOCAL_OVERVIEW_SUBSECTION = re.compile(
    r"^(?:appendix|annex|section|chapter|week|unit|module|lesson|lab(?:oratory)?|assignment|"
    r"(?:course )?prerequisites?|приложение|раздел|глава|недел[яи]|модуль|урок|"
    r"лабораторн\w*|задани\w*|пререквизит\w*|қосымша|бөлім|тарау|апта|"
    r"зертхан\w*|тапсырма\w*)\b", re.I,
)
_LOCAL_OVERVIEW_ALTERNATE_COURSE = re.compile(
    r"\b(?:for|of|from|in)\s+(?:an? |the )?(?:another|other|different|unrelated|foreign|prerequisite|referenced)"
    r"\s+(?:course|subject|module|discipline)\b|"
    r"\b(?:для|из)\s+(?:другого|иного|смежного|предшествующего)\s+(?:курса|предмета)\b|"
    r"\b(?:басқа|бөлек)\s+(?:пән|курс)\s+үшін\b", re.I,
)
# This exact current-course metadata is not a prerequisite's syllabus.
# Normal extraction may flatten the standalone «Силлабус» cover and this
# next field into a joined heading. Do not reopen any named/unknown,
# foreign, or qualified prerequisite section.
_LOCAL_NO_PREREQ_METADATA = re.compile(r"^пререквизиты\s*[:|–—-]\s*не предусмотрены\s*\.?$",re.I)
_LOCAL_OVERVIEW_OTHER_SYLLABUS = re.compile(
    r"^(?:(?:appendix|section|annex|приложение|раздел|қосымша|бөлім)"
    r"(?:\s+[\w.-]{1,8})?\s*[:.)—–-]\s*)?"
    r"(?:"
    r"(?:another|other|different|unrelated|foreign|prerequisite|sample|example|reference|referenced)"
    r"[\s‐‑–—-]+(?:(?:course|subject|module|discipline)\s+)?(?:syllabus|course outline)|"
    r"(?:(?:course|subject|module)\s+)?(?:syllabus|course outline)"
    r"(?:\s+(?:of|for|from)\s+|\s*[:(—–-]\s*)(?:an? |the )?"
    r"(?:another|other|different|unrelated|foreign|prerequisite|sample|example|reference|referenced)"
    r"(?:[\s‐‑–—-]+(?:course|subject|module|discipline))?|"
    r"(?:силлабус|программа курса)\s+(?:другого|иного|смежного|предшествующего)\s+(?:курса|дисциплины|предмета)|"
    r"(?:силлабус|программа курса)\s+(?:(?!пререквизиты\s*[:|–—-]\s*не предусмотрены\s*\.?$)(?:для )?пререквизит\w*|(?:другой|иной) дисциплины)|"
    r"(?:другой|иной|вспомогательный|учебный образец)\s+силлабус|"
    r"(?:басқа|бөлек|алдыңғы)\s+(?:пәннің|курстың)\s+силлабус\w*|"
    r"(?:пререквизит\w*|үлгі)\s+силлабус\w*"
    r")\b", re.I,
)


def local_course_overview_scope_quote_safe(text: str) -> bool:
    normalized = normalize("NFKC", text)
    key = _key(normalized)
    return (bool(text.strip()) and _safe_quote_for_text(text) and _safe_quote_for_text(normalized)
            and not _FOCUSED_HEADING_FORMAT.search(text)
            and not _FOCUSED_SCOPE_VETO.search(key)
            and not _LOCAL_OVERVIEW_ALTERNATE_COURSE.search(key))


def local_course_overview_scope_end(snapshot: FullSyllabusContext) -> int | None:
    """Return the end of positively scoped front matter or deny ambiguous scope.

    Both legacy structured and literal rescue answers use the same boundary.
    Separate titles, duplicate section labels, stale/foreign scope, and any
    overview after a subordinate section are not a basis for choosing a
    course/version. Distinct early description/outcome sections and ordinary
    prerequisites after them remain allowed. Quotes keep exact source bytes.
    """
    if snapshot.coverage != "manifest_verified" or _focused_stale_section(snapshot.full_text):
        return None
    titles, codes, sections = set(), set(), set()
    previous = ""
    pending_title = pending_body = course_level = False
    boundary = len(snapshot.full_text)
    cursor = 0
    for raw in snapshot.full_text.splitlines(keepends=True):
        offset, cursor = cursor, cursor + len(raw)
        line = _key(_FOCUSED_HEADING_FORMAT.sub("", normalize("NFKC", raw)))
        line = re.sub(r"^[#>*-]{1,6}\s*", "", line)
        if not line:
            continue
        if (_LOCAL_OVERVIEW_OTHER_SYLLABUS.match(line)
                or previous and _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(previous + " " + line)):
            return None
        if _LOCAL_OVERVIEW_SUBSECTION.match(line) and not _LOCAL_NO_PREREQ_METADATA.fullmatch(line):
            boundary = min(boundary, offset)
        previous = line
        title = _LOCAL_OVERVIEW_TITLE.fullmatch(line)
        code = _LOCAL_OVERVIEW_COURSE_CODE.fullmatch(line)
        section = _LOCAL_OVERVIEW_SCOPE_LABEL.match(line)
        if offset >= boundary and section:
            return None
        if code:
            codes.add(code["code"])
            if len(codes) > 1:
                return None
        if pending_title:
            if title or section or code or offset >= boundary:
                return None
            titles.add(line)
            pending_title = False
        if title:
            pending_title = not bool(title["title"])
            if not pending_title:
                titles.add(title["title"])
        if len(titles) > 1:
            return None
        if pending_body:
            # Legacy DOCX headings may be followed by the body in the next
            # stored paragraph. Check it too, not only the inline form.
            if title or section or code or offset >= boundary or not local_course_overview_scope_quote_safe(raw):
                return None
            pending_body = False
        if section:
            if section.lastgroup in sections:
                return None
            sections.add(section.lastgroup)
            course_level |= bool(_LOCAL_COURSE_LEVEL_HEADING.match(line))
            if (not course_level and not titles) or not local_course_overview_scope_quote_safe(raw):
                return None
            pending_body = not bool(line[section.end():].strip())
    return None if pending_title else boundary


def local_course_overview_excerpt(snapshot: FullSyllabusContext) -> tuple[int, str] | None:
    """One literal course-level line in the first page/paragraph, not a later section.

    Prior metadata must be explicitly course-identifying. This intentionally
    does not add a general document parser, guess undocumented scope, or
    expand the legacy structured path when the source is ambiguous.
    """
    boundary = local_course_overview_scope_end(snapshot)
    if boundary is None or not snapshot.spans:
        return None
    span = snapshot.spans[0]
    if span.locator not in ("page:1", "paragraph:1"):
        return None
    metadata = 0
    for match in re.finditer(r"[^\r\n]+", span.excerpt):
        raw = match[0]
        line = raw.strip()
        if not line:
            continue
        if not _LOCAL_OVERVIEW_HEADING.fullmatch(line):
            # The only permitted preceding nonempty lines are a root syllabus
            # label or complete explicit title/code, never arbitrary prose.
            title = _LOCAL_OVERVIEW_TITLE.fullmatch(line)
            if (metadata >= 3 or not local_course_overview_scope_quote_safe(line)
                    or not ((title and title["title"]) or _LOCAL_OVERVIEW_COURSE_CODE.fullmatch(line)
                            or _LOCAL_SYLLABUS_ROOT.fullmatch(line))):
                return None
            metadata += 1
            continue
        start = match.start() + len(raw) - len(raw.lstrip())
        end = start + len(line)
        if (span.start + end > boundary or len(line) > 300 or span.excerpt.count(line) != 1
                or not local_course_overview_scope_quote_safe(line) or any(ord(c) < 32 for c in line)
                or re.search(r"[\u2028\u2029]|\[\d+\]", line)
                or _flags(line) & {"exception", "negated", "optional"}
                or not _focused_neighbors_clear(snapshot, 0, start, end)):
            return None
        return 0, line
    return None


def _focused_original_partial(
    content: str, snapshot: FullSyllabusContext, *, locale: Locale, question: str,
) -> ValidatedAnswer | None:
    """After one absent quote, publish at most one positively responsive original line."""
    if (locale not in _NOTES or snapshot.coverage != "manifest_verified"
            or explicit_translation_locale(question) is not None
            or _weeks(question) or _LINE_QUERY.search(question)):
        return None
    key = _key(question)
    fields = _FOCUSED_FIELDS.get(key.removesuffix("?"))
    outline = locale == "en" and key.removesuffix(".") == _FOCUSED_OUTLINE
    definition_term = _requested_definition_term(question) if not fields and not outline else None
    if not (fields or outline or definition_term):
        return None

    answer = _decode(content)  # No combination with schema recovery or a declared conflict.
    if (answer.status not in ("grounded", "partial") or len(answer.claims) != 2
            or (answer.note.strip() and not _safe_quote_for_text(answer.note))):
        return None
    if _key(answer.claims[0].text) == _key(answer.claims[1].text):
        return None
    present = []
    for claim in answer.claims:
        if len(claim.quotes) != 1:
            return None
        quote, = claim.quotes
        if any(not _safe_quote_for_text(text) or any(ord(c) < 32 for c in text)
               for text in (claim.text, quote)):
            return None
        if quote in snapshot.full_text:
            present.append(claim)
    if len(present) != 1:
        return None  # Missing, duplicate, ambiguous and token-boundary failures are not interchangeable.
    survivor, = present
    located = _locate(survivor.quotes[0], snapshot, [span.start for span in snapshot.spans])
    original = located.text
    if (len(located.ranges) != 1 or original != located.surrounding.strip()
            or len(_clauses(original)) != 1 or _flags(original)):
        return None  # Whole single line only; never strip an adjoining qualifier.
    index, start, end = located.ranges[0]
    if (not _focused_neighbors_clear(snapshot, index, start, end)
            or _focused_stale_section(snapshot.full_text)):
        return None
    assertion, _, verified = _verify_claim(
        survivor.text.strip(), (located,), snapshot, locale=locale, question=question,
        status="partial", requested_week=set(), grading=None,
    )
    if not verified:  # No source-only heuristic quote fallback as proof of a model assertion.
        return None

    if fields:
        values = _values(original)
        if len(values) != 1 or _values(assertion) != values or _flags(assertion):
            return None
        field = (_labels(original) & _ASSESSMENTS, values[0][1])
        if field not in fields:
            return None
        # The entire source line, not merely an overlapping percent/date,
        # must be the requested fact. Do not append another topic on the line.
        skeleton = (_DATE if field == _PROJECT_DATE else _NUMBER).sub("@", _key(original))
        if not _FOCUSED_SOURCE_FRAMES[field].fullmatch(skeleton):
            return None
        _require_requested_fields(question, [original], "partial")
    elif outline:
        # Existing positive outline proof requires unique objective, deadline,
        # deliverable and a coherent exact grading table; unrelated lines lose.
        if original not in _verified_outline_excerpts(question, snapshot, []):
            return None
    else:
        definition = _definition_key(original)
        if (definition is None or _named_definition_term(definition[0]) != definition_term
                or sum(1 for line in snapshot.full_text.splitlines()
                       if (other := _definition_key(line))
                       and _named_definition_term(other[0]) == definition_term) != 1):
            return None

    _require_conflicts("partial", [original], snapshot)
    span = snapshot.spans[index]
    if span.excerpt[start:end] != original:
        return None
    digest = sha256((span.locator + "\x00" + original).encode()).hexdigest()
    notes = _NOTES[locale]
    return ValidatedAnswer(
        "partial", "grounded", notes["quote"] + ": «" + original + "» [1]\n" + notes["partial"],
        (Citation(span.chunk_id, span.locator, start, end, digest),), AnswerRejection.QUOTE,
    )



# Missing-output recovery is deliberately not the claim/quote recovery above.
# Only a literal, single question about one named deadline can ask for a local
# date line. No semantic answer, inferred date, translation, or broad lookup.
_MISSING_DEADLINE_QUESTIONS = {
    "en": {
        "project": frozenset((
            "what is the project deadline", "when is the project deadline",
            "what is the deadline for the project", "when is the project due",
            "what is the project submission deadline", "when is the project submission deadline",
            "when must the project be submitted",
        )),
        "final_project": frozenset((
            "what is the final project deadline", "when is the final project deadline",
            "when is the final project due", "what is the final project submission deadline",
        )),
        "submission": frozenset((
            "what is the submission deadline", "when is the submission deadline",
            "what is the submission cutoff", "when is the submission cutoff",
        )),
    },
    "ru": {
        "project": frozenset((
            "когда дедлайн проекта", "какой дедлайн проекта", "когда срок сдачи проекта",
            "какой срок сдачи проекта", "когда нужно сдать проект", "когда сдавать проект",
            "какого числа сдавать проект", "когда крайний срок сдачи проекта",
        )),
        "final_project": frozenset((
            "когда дедлайн финального проекта", "когда сдавать финальный проект",
            "когда срок сдачи финального проекта", "когда нужно сдать финальный проект",
        )),
        "submission": frozenset((
            "когда дедлайн сдачи", "когда срок сдачи", "какой срок сдачи",
            "когда крайний срок сдачи",
        )),
    },
}
_MISSING_DEADLINE_LABELS = {
    "project": (
        r"(?:the )?project (?:submission )?deadline|"
        r"(?:дедлайн|(?:крайний )?срок сдачи) проекта"
    ),
    "final_project": (
        r"(?:the )?final project (?:submission )?deadline|"
        r"(?:дедлайн|(?:крайний )?срок сдачи) финального проекта"
    ),
    "submission": (
        r"(?:the )?submission (?:deadline|cutoff)|"
        r"(?:дедлайн сдачи|(?:крайний )?срок сдачи)"
    ),
}
_MISSING_DEADLINE_FRAMES = {
    name: re.compile(rf"(?:{label})(?: is|\s*[:|—–-])\s*@\.?")
    for name, label in _MISSING_DEADLINE_LABELS.items()
}
_DEADLINE_SUBJECT = re.compile(r"\b(?:projects?|submission\w*|проект\w*|сдач\w*|жоба\w*|тапсыру\w*)\b", re.I)
_DEADLINE_SIGNAL = re.compile(
    r"\b(?:due|deadlines?|cutoffs?|extensions?|reschedul\w*|postpon\w*|defer\w*|delay\w*|"
    r"дедлайн\w*|срок\w*|перенос\w*|перенес\w*|отлож\w*|продлен\w*|мерзім\w*)\b", re.I,
)
_DEADLINE_DATEISH = re.compile(
    rf"(?<!\w)(?:\d{{1,2}}[./-]\d{{1,2}}(?!\d)|\d{{4}}-\d{{1,2}}|"
    rf"{_MONTH}\s+\d{{1,2}}|\d{{1,2}}\s+{_MONTH})(?!\w)|"
    r"\b(?:next|last|this) (?:week|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
    r"\b(?:следующ\w*|прошл\w*|эт\w*) (?:недел\w*|понедельник\w*|пятниц\w*)\b",
    re.I,
)
# Whole-source headings are not reliably scoped by stored text. A different
# draft/conditional schedule makes this special recovery unsafe even if the
# date line itself is several extraction spans away. Do not broaden this
# veto to normal verified answers.
_DEADLINE_UNCERTAIN_HEADER = re.compile(
    r"^(?:[#>*-]{1,6}\s*)?"
    r"(?:(?:appendix|section|приложение|раздел)\s*[\w.-]{0,8}\s*[:.)—–-]\s*)?"
    r"(?:(?:old|prior|previous|earlier|former|outdated|superseded|obsolete|archived|draft|"
    r"conditional|alternative|tentative|provisional|sample|example)\s*"
    r"(?:(?:grading|assessment|course|project(?: submission)?|submission) (?:schedule|policy|scheme)|"
    r"schedule|deadlines?|dates?|assessment|project(?: submission)?|submission|syllabus|only)?"
    r"(?:\s+version)?(?:\s*[:.;,()—–-]|$)|"
    r"(?:if\s|only (?:if|for|when)\s|for .{1,65} only\b)|"
    r"(?:условн\w*|альтернативн\w*|предварительн\w*|стар\w*|архивн\w*|чернов\w*)\s*"
    r"(?:расписани\w*|срок\w*|дедлайн\w*|проект\w*|силлабус\w*)?(?:\s*[:.;,()—–-]|$)|"
    r"(?:если\s|только (?:если|для|при)\s))",
    re.I,
)


# Distant section qualifiers and unlabelled hand-in dates can apply to an
# otherwise exact line. Their absence is checked across the selected source,
# not by assuming a nearest-N-line section boundary.
_DEADLINE_GROUP_HEADER = re.compile(
    r"^(?:[#>*-]{1,6}\s*)?"
    r"(?:(?:appendix|section|приложение|раздел)\s*[\w.-]{0,8}\s*[:.)—–-]\s*)?"
    r"(?:(?:course )?(?:schedule|calendar|timetable|deadlines?|dates?|assessment(?: schedule)?|"
    r"расписани\w*|график\w*|календар\w*|срок\w*)(?:\s+(?:for|of|для)\s+|\s*[(\[:—–-]\s*)"
    r"(?:the )?(?:groups?|sections?|cohorts?|tracks?|streams?|групп\w*|поток\w*|подгрупп\w*)\s+[\w.-]+|"
    r"(?:for |для )?(?:group|section|cohort|track|stream|группа|группы|поток|подгруппа)\s+[\w.-]+"
    r"(?:\s*[:—–-]\s*(?:schedule|calendar|timetable|deadlines?|dates?|расписани\w*|график\w*|срок\w*).*)?|"
    r"(?:group|section|cohort|track|stream|группа|поток)\s+[\w.-]+\s+(?:only|schedule|"
    r"calendar|timetable|deadlines?|dates?|расписани\w*|график\w*|срок\w*))"
    r"(?:\s*[:.;,()—–-]|\s*$)",
    re.I,
)
_DEADLINE_HANDIN = re.compile(
    r"\b(?:hand(?:ed|ing)?[ -]in|turn(?:ed|ing)?[ -]in|submit(?:ted|ting)?|upload(?:ed|ing)?|submission|"
    r"сдать|сда[её]т\w*|предоставить|отправить)\b", re.I,
)
_DEADLINE_TIME_WORD = re.compile(
    r"\b(?:by|before|on|until)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|midnight|noon)\b|"
    r"\bдо\s+(?:понедельника|вторника|среды|четверга|пятницы|субботы|воскресенья|полуночи)\b", re.I,
)
_DEADLINE_SCHEDULE = re.compile(r"\b(?:schedule|calendar|timetable|расписани\w*|календар\w*|график\w*)\b", re.I)
_DEADLINE_SCHEDULE_UNCERTAIN = re.compile(
    r"\b(?:preliminary|tentative|provisional|subject to|may be revised|can be revised|may be amended|"
    r"may change|can change|not final|approximate|"
    r"предварительн\w*|ориентировочн\w*|может измениться|может быть изменен\w*)\b", re.I,
)


_EXPLICIT_INDEPENDENT_EXAM = re.compile(
    r"final exam\s*:\s*scheduled(?: on)?\s*@\.?", re.I,
)


def _missing_deadline_scope_clear(snapshot: FullSyllabusContext, original: str, requested: str, *,
                                  allow_following_independent_exam: bool = False) -> bool:
    if _focused_stale_section(snapshot.full_text):
        return False
    previous = ""
    for raw in snapshot.full_text.splitlines():
        if raw.strip() == original:
            previous = _key(raw)
            continue
        # Normalization can only veto, never create a positive date fact.
        line = _key(_FOCUSED_HEADING_FORMAT.sub("", normalize("NFKC", raw)))
        if not line:
            continue
        adjacent = previous + " " + line
        if (_DEADLINE_UNCERTAIN_HEADER.match(line) or _DEADLINE_GROUP_HEADER.match(line)
                or (previous and _DEADLINE_GROUP_HEADER.match(adjacent))
                or (_DEADLINE_SCHEDULE.search(adjacent) and _DEADLINE_SCHEDULE_UNCERTAIN.search(adjacent))):
            return False
        dateish = bool(_DATE.search(line) or _DEADLINE_DATEISH.search(line) or _weeks(line)
                       or _DEADLINE_TIME_WORD.search(line))
        signal, subject = bool(_DEADLINE_SIGNAL.search(line)), bool(_DEADLINE_SUBJECT.search(line))
        handin = bool(_DEADLINE_HANDIN.search(line))
        other_assessment = _labels(line) & (_ASSESSMENTS - {"project"})
        if (dateish and (handin or _DEADLINE_HANDIN.search(previous))
                and (requested == "submission" or subject or not other_assessment)):
            return False  # unscoped or same-subject hand-in date, including a split line
        if subject and (signal or dateish):
            return False  # another statement (even the same date) is not a unique proof
        if dateish and _DEADLINE_SUBJECT.search(previous):
            # A positive standalone exam-event grammar after an already
            # complete project declaration cannot be its wrapped due date.
            # The existing one-target delivery recovery retains its old
            # conservative behavior; broad local partial alone opts in.
            if not (allow_following_independent_exam and requested == "project"
                    and previous == _key(original) and len(tuple(_DATE.finditer(line))) == 1
                    and _EXPLICIT_INDEPENDENT_EXAM.fullmatch(_DATE.sub("@", line))):
                return False  # another possible split deadline
        if signal and not other_assessment:
            return False  # unscoped second deadline is not assigned to this field
        if (signal or subject or re.search(r"\b(?:dates?|дат\w*)\b", line)) and (
                _FOCUSED_SCOPE_VETO.search(line)
                or _flags(line) & {"exception", "negated", "optional"}
                or re.search(r"\b(?:tentative|provisional|may change|can change|guidelines only|предварительн\w*|может измениться)\b", line)):
            return False
        previous = line
    return True


def _local_missing_deadline(
    content: str, snapshot: FullSyllabusContext, *, locale: Locale, question: str,
) -> ValidatedAnswer | None:
    """Known explicit provider 'missing' plus one exact local date line, or unchanged missing.

    Caller must enforce provider production, complete selected source, no
    recent/task/follow-up context, exact current release and metered result.
    Publication still uses the existing source/consent/release and offset
    checks in the same settlement/message/receipt transaction.
    """
    if (locale not in _MISSING_DEADLINE_QUESTIONS or snapshot.coverage != "manifest_verified"
            or not _safe_quote_for_text(question) or any(ord(c) < 32 for c in question)
            or _FOCUSED_HEADING_FORMAT.search(question)):
        return None
    key = _key(question).removesuffix("?")
    requested = [field for field, questions in _MISSING_DEADLINE_QUESTIONS[locale].items()
                 if key in questions]
    if len(requested) != 1:
        return None
    reply = _decode(content)
    if (reply.status != "missing" or reply.claims
            or (reply.note.strip() and not _safe_quote_for_text(reply.note))):
        return None

    frame = _MISSING_DEADLINE_FRAMES[requested[0]]
    originals = []
    for raw in snapshot.full_text.splitlines():
        line = raw.strip()
        if not line or len(line) > 180 or _FOCUSED_HEADING_FORMAT.search(line):
            continue
        normalized = _key(line)
        dates = tuple(_DATE.finditer(normalized))
        if len(dates) != 1 or not frame.fullmatch(_DATE.sub("@", normalized)):
            continue
        try:
            # Full calendar date only; invalid, relative, ambiguous and
            # yearless dates cannot prove a delivery deadline.
            value = _date_key(dates[0])
        except ValueError:
            return None
        if (len(value) != 10 or _values(line) != ((value, "date"),)
                or _flags(line) or not _safe_quote_for_text(line)):
            return None
        originals.append(line)
    if len(originals) != 1:
        return None
    original, = originals
    if not _missing_deadline_scope_clear(snapshot, original, requested[0]):
        return None
    located = _locate(original, snapshot, [span.start for span in snapshot.spans])
    if len(located.ranges) != 1 or original != located.surrounding.strip():
        return None
    index, start, end = located.ranges[0]
    if not _focused_neighbors_clear(snapshot, index, start, end):
        return None
    _require_conflicts("partial", [original], snapshot)
    span = snapshot.spans[index]
    if span.excerpt[start:end] != original:
        return None
    digest = sha256((span.locator + "\x00" + original).encode()).hexdigest()
    intro = {
        "en": "The AI reply did not confirm the deadline. Local exact excerpt from the selected syllabus (not an AI-generated claim):",
        "ru": "AI не подтвердил срок. Локальная точная выдержка из выбранного силлабуса (не утверждение AI):",
    }[locale]
    return ValidatedAnswer("partial", "grounded", intro + "\n«" + original + "» [1]",
                           (Citation(span.chunk_id, span.locator, start, end, digest),))


def validate_for_delivery(
    content: str, snapshot: FullSyllabusContext, *, locale: Locale, question: str,
    allow_focused_original_partial: bool = False,
    allow_compact_quote_overflow: bool = False,
    compact_rows: tuple[str, ...] = (), allow_row_binding: bool = False,
) -> ValidatedAnswer:
    """Server delivery may also return a labelled excerpt or a local missing notice."""
    try:
        return _validate(content, snapshot, locale=locale, question=question, delivery=True,
                         allow_compact_quote_overflow=allow_compact_quote_overflow, compact_rows=compact_rows,
                         allow_row_binding=allow_row_binding)
    except ValidationError as rejected:
        if (allow_focused_original_partial is True and rejected.reason is AnswerRejection.QUOTE
                and (allow_compact_quote_overflow is not True or rejected.quote_detail is QuoteDetail.ABSENT)):
            try:
                partial = _focused_original_partial(content, snapshot, locale=locale, question=question)
            except ValidationError:
                partial = None
            if partial is not None:
                return partial
        raise
