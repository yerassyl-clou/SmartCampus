"""New Full-chat local excerpts, without model output or routing authority.

Same reviewed local-natural proof as Auto; this adapter rechecks the
selected source and every exact citation before returning a partial answer.
It never interprets model text, writes history, opens a sender or changes
the existing provider operation's accounting.
"""
from hashlib import sha256
from types import SimpleNamespace
import re
from unicodedata import normalize

from .context import FullSyllabusContext
from .local_focus import _current_scope
from .local_natural_answer import broad_identity_clear, local_natural_answer
from .local_natural_intents import NaturalIntent, natural_intent
from .prompt import explicit_translation_locale, question_transform
from .validate import Citation, ValidatedAnswer, _safe_quote_for_text, known_prompt_directive, local_course_overview_scope_quote_safe


# Original excerpts only for a closed request to translate the selected
# syllabus. Do not claim that local extraction translates the document,
# nor interpret a request about another file or a free-form topic as this.
_SELECTED_TRANSLATION = re.compile(
    r"(?:(?:please\s+)?translate\s+(?:(?:this|the|selected|the selected)\s+)?"
    r"(?:syllabus|course outline)\s+(?:into|to|in)\s+(?:english|russian|kazakh)|"
    r"(?:пожалуйста\s+)?перевед(?:и|ите)\s+(?:(?:этот|выбранный|данный)\s+)?"
    r"(?:силлабус|программу курса)\s+на\s+(?:английский|русский|казахский)(?:\s+язык)?|"
    r"(?:(?:осы|бұл|таңдалған)\s+)?силлабусты\s+(?:ағылшын|орыс|қазақ)\s+тіліне\s+"
    r"аудар(?:ыңыз|ып бер(?:іңіз)?)?)",
    re.I,
)
_ORIGINAL_ONLY = {
    "en": "The translation could not be verified. The following local excerpts retain the original language; this is not a translation.",
    "ru": "Перевод не удалось подтвердить. Ниже локальные выдержки на языке оригинала; это не перевод.",
    "kk": "Аударма расталмады. Төменде түпнұсқа тіліндегі жергілікті үзінділер берілген; бұл аударма емес.",
}


def full_local_natural(source, *, question, locale, document_id, course_title):
    if (type(source) is not FullSyllabusContext or source.coverage != "manifest_verified"
            or source.document_id != document_id or locale not in _ORIGINAL_ONLY
            or type(question) is not str or not _safe_quote_for_text(question)
            or known_prompt_directive(question) or known_prompt_directive(source.full_text)):
        return None
    scope = _current_scope(source)
    # The local proof may stop before a copyright/foreign appendix. Apply
    # the identity veto to that already-bounded prefix, not the excluded
    # tail. This view is never a new source, manifest or provider payload.
    if scope is None or not broad_identity_clear(SimpleNamespace(full_text=source.full_text[:scope]),course_title):
        return None
    intent = natural_intent(question, course_title)
    if intent.blocked:
        return None
    translating = question_transform(question) == "translate"
    if translating:
        # The server's effective locale already binds the explicit target.
        phrase = " ".join(normalize("NFKC", question).casefold().split()).rstrip(".?!")
        if explicit_translation_locale(question) != locale or not _SELECTED_TRANSLATION.fullmatch(phrase):
            return None
        intent = NaturalIntent(("overview", "grading", "deadlines"), unknown=True)
    if not intent.fields:
        return None
    result, covered = local_natural_answer(source, intent, locale)
    if (not result or not covered or result.get("locale") != locale
            or result.get("kind") != "grounded" or not isinstance(result.get("text"), str)
            or not 1 <= len(result.get("citations", ())) <= 32
            or not _safe_quote_for_text(re.sub(r"\[\d+\]", "", result["text"]))):
        return None
    by_id = {str(span.chunk_id): span for span in source.spans}
    citations=[]; seen=set()
    for row in result["citations"]:
        if type(row) is not dict or set(row) != {"document_id", "chunk_id", "page_or_section", "quote"}:
            return None
        chunk=row["chunk_id"]; span=by_id.get(chunk); quote=row["quote"]
        if (span is None or chunk in seen or row["document_id"] != str(source.document_id)
                or row["page_or_section"] != span.locator or type(quote) is not str
                or not local_course_overview_scope_quote_safe(quote)
                or span.excerpt.count(quote)!=1 or source.full_text.count(quote)!=1):
            return None
        start=span.excerpt.index(quote); end=start+len(quote)
        if span.start+end>scope:
            return None
        digest=sha256((span.locator+"\0"+quote).encode()).hexdigest()
        citations.append(Citation(span.chunk_id,span.locator,start,end,digest))
        seen.add(chunk)
    markers={int(x) for x in re.findall(r"\[(\d+)\]", result["text"])}
    if markers!=set(range(1,len(citations)+1)):
        return None
    text=(_ORIGINAL_ONLY[locale]+"\n" if translating else "")+result["text"]
    if len(text)>12_000:
        return None
    return ValidatedAnswer("partial","grounded",text,tuple(citations))
