"""Bounded presentation-only recovery for a complete compact CF response.

This module does not repair JSON, infer new facts, or make another request.
Only whole, independently validated assertions can be published. The caller
must separately prove canonical route, selected source and metered delivery.
"""
from dataclasses import replace
import json
import re
from unicodedata import normalize

from . import validate as v
from .cf_quote_delivery import _safe_input
from .diagnostics import diagnostic
from .local_natural_answer import source_conflict
from .local_natural_intents import natural_intent


_PARTIAL = {
    "en": "Only supported parts of the AI answer are shown.",
    "ru": "Показаны только подтверждённые части ответа ИИ.",
    "kk": "ЖИ жауабының тек расталған бөліктері көрсетілді.",
}
# Split complete sentences, not comma/semicolon clauses, decimal numbers,
# bare list numbers, or an isolated qualifier attached to another assertion.
_SENTENCES = re.compile(r"(?<=[.!?]) +(?=[A-ZА-ЯЁӘІҢҒҮҰҚӨҺ])")
_GENERIC_TERMS = frozenset(("course", "student", "students", "subject", "syllabus",
                            "курс", "курсе", "курса", "студенты", "пән", "пәнде", "силлабус"))


def _safe_text(s):
    return (type(s) is str and normalize("NFKC", s) == s
            and v._safe_quote_for_text(s) and not v.known_prompt_directive(s)
            and all(c.isprintable() or c in "\r\n\t" for c in s))


def _safe_scope(source, question, locale):
    return (source.coverage == "manifest_verified" and locale in _PARTIAL
            and _safe_input(question) and not natural_intent(question).blocked
            and not source_conflict(source))


def _grouped(items, source, locale, question, withheld):
    if not items:
        return None
    raw = json.dumps({"status": "partial", "claims": items, "note": ""}, ensure_ascii=False)
    try:
        body = v._validate(raw, source, locale=locale, question=question, delivery=False)
    except v.ValidationError:
        return None
    if body.kind != "grounded" or body.status != "partial" or not body.citations:
        return None
    text = body.text.removesuffix(v._NOTES[locale]["partial"]).rstrip() + "\n" + _PARTIAL[locale]
    if len(text) > 12_000:
        return None
    return replace(body, text=text, withheld=withheld)


_OVERFLOW_PARTIAL = {
    "en": "The AI returned more items than requested. Only a verified subset is shown; other items are omitted.",
    "ru": "ИИ вернул слишком много пунктов. Показана только подтверждённая часть; остальные пункты опущены.",
    "kk": "ЖИ тым көп тармақ қайтарды. Тек расталған бөлігі көрсетілді; басқа тармақтар берілмеді.",
}


def _recover_wrapper(content, source, *, locale, question):
    """Remove one whole wrapper only. No schema or evidence salvage inside."""
    if type(content) is not str or len(content.encode()) > 48_000:
        return None
    clean = content.strip(" \t\r\n")
    if clean.startswith("\ufeff"):
        label = "json_bom"
        inner = clean[1:]
    elif clean.startswith('"'):
        label = "json_string"
        inner = json.loads(clean)
    elif clean.startswith("```"):
        label = "json_fence"
        header, _, rest = clean.partition("\n")
        inner, separator, footer = rest.rpartition("\n")
        if (not separator or footer.strip(" \t") != "```"
                or not re.fullmatch(r"```[ \t]*(?:json)?[ \t]*\r?", header, re.ASCII | re.I)):
            return None
    else:
        return None
    inner = inner.strip(" \t\r\n")
    if not inner.startswith("{") or not inner.endswith("}"):
        return None
    body = v.validate_answer(inner, source, locale=locale, question=question)
    if (body.status in ("grounded", "partial") and body.kind == "grounded"
            and body.citations and body.withheld is None):
        diagnostic("cloudflare", "verified_wrapper", label, usage_known=True)
        return body
    return None


def recover_formatting(content, source, *, question, locale, validation_question, rejected):
    """Normalize only bounded, complete JSON with the existing proof rules.

    For ordinary shape mistakes, repair only insignificant formatting. For
    excess claims, inspect up to 48 complete items and 96 total quotes (no
    uninspected tail). Whole items with absent/malformed evidence may be
    left out, not repaired. Keep the old 12-claim publication cap, strict
    citation and whole-source conflict checks; never forward an unsupported
    model assertion. Unknown fields/JSON, unsafe text and hard bounds deny.

    rejected=None is used solely when the old overflow parser returned an
    all-missing result; it cannot change an ordinary <=12-claim answer.
    """
    if rejected is not None and (rejected.reason is v.AnswerRejection.JSON
                                 or rejected.schema_detail is v.AnswerSchemaDetail.ROOT_TYPE):
        if not _safe_scope(source, question, locale):
            return None
        try:
            return _recover_wrapper(content, source, locale=locale, question=validation_question)
        except (ValueError, RecursionError):
            return None
    quote_shape = (rejected is not None and rejected.reason is v.AnswerRejection.QUOTE
                   and rejected.quote_detail in (v.QuoteDetail.ABSENT, v.QuoteDetail.AMBIGUOUS))
    if (rejected is not None and rejected.reason not in (v.AnswerRejection.SCHEMA, v.AnswerRejection.DEFAULT)
            and not quote_shape or not _safe_scope(source, question, locale)):
        return None
    data = v._decode_json(content)
    if (type(data) is not dict or set(data) not in ({"status", "claims"}, {"status", "claims", "note"})
            or data.get("status") not in ("grounded", "partial")
            or type(data.get("claims")) is not list
            or not 1 <= len(data["claims"]) <= v._MAX_EXTENDED_CF_CLAIMS):
        return None
    excess = len(data["claims"]) > v._MAX_PUBLISHED_CLAIMS
    if rejected is None and not excess:
        return None
    note = data.get("note", "")
    if type(note) is not str or len(note) > 650 or note.strip() and not _safe_input(note):
        return None
    starts = [span.start for span in source.spans]
    layout = v._CompactLayout(source.full_text)
    formatted = "note" not in data
    missing = False
    seen = {}
    texts = []
    keep = []
    total_quotes = 0
    for item in data["claims"]:
        if type(item) is not dict or set(item) not in ({"text", "quotes"}, {"text"}):
            return None
        text = item.get("text")
        if type(text) is not str or len(text) > 650:
            return None
        # Empty placeholder text may not become a claim. Still inspect all
        # its source pointers below; ordinary <=12 shape repair stays strict.
        empty_text = not text.strip()
        if empty_text:
            if not excess or any(c not in " \r\n\t" for c in text):
                return None
            normalized = ""
        else:
            if not _safe_text(text):
                return None
            # Only presentation whitespace changes, not punctuation, case,
            # words, numbers, or logical operators. Quote content stays exact.
            normalized = " ".join(text.split())
            if not _safe_input(normalized):
                return None
            texts.append(normalized)
        formatted = formatted or normalized != text or "quotes" not in item
        quotes = item.get("quotes", [])
        if type(quotes) is str:
            quotes = [quotes]
            formatted = True
        if excess and quotes is None:
            quotes = []
        max_quotes = v._MAX_COMPACT_CLAIM_QUOTES if excess else 3
        if (type(quotes) is not list or len(quotes) > max_quotes
                or any((type(q) is not str and not (excess and q is None))
                       or type(q) is str and len(q) > 450 for q in quotes)):
            return None
        total_quotes += len(quotes)
        normalized_raw = tuple(q.strip() if type(q) is str else None for q in quotes)
        if total_quotes > v._MAX_EXTENDED_CF_QUOTES or len(set(normalized_raw)) != len(quotes):
            return None
        discarded = empty_text or not quotes
        exact = []
        ranges = {}
        for quote in quotes:
            if quote is None or not quote.strip():
                discarded = True
                continue
            if not _safe_text(quote) or not _safe_input(quote.strip()):
                return None
            normalized_quote = quote.strip()
            formatted = formatted or normalized_quote != quote
            try:
                located = v._locate(normalized_quote, source, starts, layout=layout)
            except v._LocationFailure as exc:
                # A nonempty quote that cannot be attributed to this
                # manifest might be invented or refer to another owner.
                # Extended overflow accepts missing/empty placeholders
                # but never combines count recovery with an unlocatable
                # alleged source. The existing narrow <=12 quote path
                # and independent local recovery remain available.
                if excess or exc.detail not in (v.QuoteDetail.ABSENT, v.QuoteDetail.AMBIGUOUS):
                    return None
                discarded = True
                continue
            if located.text in exact:
                return None
            exact.append(located.text)
            for idx, a, b in located.ranges:
                lo, hi = ranges.get(idx, (a,b))
                ranges[idx] = min(lo, a), max(hi, b)
        if any(not v._safe_quote_for_text(source.spans[i].excerpt[a:b]) for i, (a,b) in ranges.items()):
            return None
        if not empty_text:
            key = v._key(normalized)
            # Pure repetition of the same claim AND source pointers can be
            # omitted after full validation of its shape/pointer safety.
            # Different claim text or evidence is never silently merged.
            signature = (normalized, normalized_raw, tuple(exact), discarded)
            if key in seen:
                if not excess or seen[key] != signature:
                    return None
                continue
            seen[key] = signature
        if discarded:
            missing = True
        else:
            keep.append({"text": normalized, "quotes": exact})
    if (not excess and not formatted) or not keep:
        return None
    clauses = [c for text in texts for c in v._clauses(text)]
    if len(clauses) > (v._MAX_COMPACT_VERIFIED_CLAUSES if excess else 48) or v._conflicts(clauses):
        return None
    if missing and any(v._flags(c) & {"negated", "mandatory", "optional", "exception"} for c in clauses):
        return None
    v._require_conflicts("partial", texts, source)
    if not excess:
        return _grouped(keep, source, locale, validation_question, v.AnswerRejection.SCHEMA)
    # The normalized payload has no uninspected tail; use the same checked
    # all-claims overflow loop, not a prefix-only revalidation. It verifies
    # every assertion/citation, checks all verified tail conflicts and only
    # then caps displayed whole claims and citation ranges.
    raw = json.dumps({"status": "partial", "claims": keep, "note": ""}, ensure_ascii=False)
    body = v._validate(raw, source, locale=locale, question=validation_question, delivery=True,
                       allow_compact_quote_overflow=True, allow_extended_cf_overflow=True)
    if body.status == "missing" and body.kind == "insufficient" and not body.citations:
        # Bounded complete overflow and all evidence/conflict checks have
        # passed, but no verified provider assertion survives. This is a
        # safe known-missing result, not another inference: the caller may
        # attempt an independently relevant local excerpt. Never pass raw
        # source equality off as an answer across languages.
        return body
    if body.status != "partial" or body.kind != "grounded" or not body.citations:
        return None
    text = body.text.removesuffix(v._NOTES[locale]["partial"]).rstrip()
    text += "\n" + _OVERFLOW_PARTIAL[locale]
    if len(text)>12_000:
        return None
    return replace(body, text=text, withheld=v.AnswerRejection.SCHEMA)


def recover_qualitative_sentences(content, source, *, question, locale, validation_question):
    """Retain independent verified sentences from a failed qualitative claim.

    No clause splitting for numeric/policy/date assertions, no source search,
    no translation guess, and no model text without unchanged strict proof.
    This path is only called after the normal result had no verified content.
    """
    if not _safe_scope(source, question, locale) or v.explicit_translation_locale(question) is not None:
        return None
    answer = v._decode(content)
    if (answer.status not in ("grounded", "partial") or not answer.claims
            or answer.note.strip() and not _safe_input(answer.note)):
        return None
    question_terms = v._words(question) - _GENERIC_TERMS
    if (not question_terms or v._values(question) or v._flags(question)
            or v._weeks(question) or v._weeks(validation_question)):
        return None
    starts = [span.start for span in source.spans]
    layout = v._CompactLayout(source.full_text)
    candidates = []
    seen = set()
    did_split = False
    # All source pointers first; never ignore an unsafe tail to rescue a
    # convenient earlier statement or drop a meaningful qualification.
    for item in answer.claims:
        if (not _safe_input(item.text) or v._values(item.text) or v._flags(item.text)
                or v._labels(item.text) & {"deadline", "credits", "duration"}
                or v._key(item.text) in seen or len(set(item.quotes)) != len(item.quotes)):
            return None
        seen.add(v._key(item.text))
        locations = []
        ranges = {}
        for quote in item.quotes:
            if not _safe_input(quote):
                return None
            try:
                located = v._locate(quote, source, starts, layout=layout)
            except v._LocationFailure:
                return None
            if (v._values(located.surrounding) or v._flags(located.surrounding)
                    or v._labels(located.surrounding) & {"deadline", "credits", "duration"}):
                return None
            if any(prev.text == located.text for prev in locations):
                return None
            locations.append(located)
            for idx, a, b in located.ranges:
                lo, hi = ranges.get(idx, (a,b))
                ranges[idx] = min(lo,a), max(hi,b)
        if any(not v._safe_quote_for_text(source.spans[i].excerpt[a:b]) for i,(a,b) in ranges.items()):
            return None
        parts = _SENTENCES.split(item.text.strip())
        if len(parts) > 8 or len(candidates) + len(parts) > 24:
            return None
        did_split = did_split or len(parts) > 1
        candidates.extend((part, locations) for part in parts)
    if not did_split:
        return None
    keep = []
    seen = set()
    for text, locations in candidates:
        if not _safe_input(text) or v._key(text) in seen:
            continue
        for located in locations:
            if not question_terms & (v._words(text) & v._words(located.text)):
                continue
            try:
                _, _, exact_assertion = v._verify_claim(
                    text, (located,), source, locale=locale, question=validation_question,
                    status="partial", requested_week=set(), grading=None)
            except v.ValidationError:
                continue
            if exact_assertion:
                keep.append({"text":text,"quotes":[located.text]})
                seen.add(v._key(text))
                break
        if len(keep) == 12:
            break
    return _grouped(keep, source, locale, validation_question, v.AnswerRejection.SEMANTIC)
