"""Additional exact Auto admission aliases, aligned with Gemini's finite catalogue.

This is deliberately a subset of the independently checked Gemini aliases:
only previously unadmitted common forms gain this new positively-scoped
lane. It grants no provider, privacy, budget, catalogue or user eligibility.
"""
from dataclasses import dataclass

from .auto_compose import local_outline_proof
from .validate import _coherent_overview_weights

_CANONICAL = {
    "objective": "What is the course objective?",
    "grading": "What is the grading breakdown?",
    "deadlines": "What are the submission deadlines?",
    "overview": "Summarize the course content.",
}
# Fixed original-language whole-question aliases already in the R4
# Gemini intent catalogue. Previously admitted Auto forms are omitted so
# their local completeness and validation contracts are unchanged.
_NEW = {
    "en": {
        "what is the course objective": ("objective", True),
        "how is the course graded": ("grading", False),
        "what are the submission deadlines": ("deadlines", False),
        "what are the main deadlines": ("deadlines", False),
        "summarize the course content": ("overview", False),
        "what is this course about": ("overview", False),
    },
    "ru": {
        "какова цель курса": ("objective", True),
        "какая разбалловка по дисциплине": ("grading", True),
        "какие дедлайны указаны в силлабусе": ("deadlines", False),
        "какие основные дедлайны": ("deadlines", False),
        "о чём этот курс": ("overview", False),
        "о чем этот курс": ("overview", False),
        "привет, о чём этот курс": ("overview", False),
        "привет, о чем этот курс": ("overview", False),
        "сделай краткое содержание силлабуса": ("overview", False),
    },
    "kk": {
        "пәннің мақсаты қандай": ("objective", True),
        "пән қалай бағаланады": ("grading", False),
        "осы пәннің бағалау жүйесін түсіндір": ("grading", False),
        "тапсыру мерзімдері қандай": ("deadlines", False),
        "пәннің мазмұнын қысқаша айт": ("overview", False),
        "бұл пән не туралы": ("overview", False),
    },
}


@dataclass(frozen=True, slots=True)
class CommonIntent:
    topic: str
    language: str
    exact_field: bool

    @property
    def validation_question(self):
        return _CANONICAL[self.topic]


def common_intent(question):
    """Same finite normalization as Gemini R4; no added text or identifiers."""
    if type(question) is not str or not 0 < len(question) <= 240:
        return None
    value=question.strip(" ").casefold().rstrip(".?!")
    for language,aliases in _NEW.items():
        found=aliases.get(value)
        if found is not None:
            return CommonIntent(found[0],language,found[1])
    return None


@dataclass(frozen=True, slots=True)
class CommonProof:
    state: str
    facts: tuple=()
    scope_end: int|None=None
    complete: bool=False
    external_scope: bool=False


def local_common_proof(snapshot,intent):
    """Reuse the positively closed P1 R2 source proof; select only requested facts.

    Whole-source scope is needed for new external admission. In an unknown
    hierarchy, the adjacent proved title/objective alone may answer the
    objective, not imply grading/deadlines in later foreign headings.
    """
    if type(intent) is not CommonIntent:
        return CommonProof("unproved")
    outline=local_outline_proof(snapshot)
    if outline.state in {"conflict","legacy","unproved"}:
        return CommonProof(outline.state,scope_end=outline.scope_end)
    field={"deadlines":"deadline"}.get(intent.topic,intent.topic)
    facts=outline.facts if field=="overview" else tuple(fact for fact in outline.facts if fact.field==field)
    if not facts:
        return CommonProof("unproved",scope_end=outline.scope_end)
    complete=False
    if intent.exact_field and field=="objective":
        complete=len(facts)==1
    elif intent.exact_field and field=="grading" and outline.external_scope:
        lines=[line.strip() for line in snapshot.full_text.splitlines() if line.strip()]
        weights=_coherent_overview_weights(lines)  # explicit declared total is required
        complete=bool(weights and tuple(fact.line for fact in facts)==weights)
    # A single cutoff does not establish every requested deadline, and
    # a broad assessment explanation/overview is not a complete answer
    # merely because its extracted facts are correct.
    # RU/KK direct deadline responses on an exact English cutoff currently
    # validate as missing. Do not spend new external budget when a safe
    # local citation already answers part of the question. The explicit
    # Full syllabus mode is unchanged; broader language support needs
    # independent validator proof.
    wire_supported = not (intent.topic == "deadlines" and intent.language != "en")
    return CommonProof("complete" if complete else "partial",facts,outline.scope_end,complete,
                       outline.external_scope and not complete and wire_supported)
