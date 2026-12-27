"""Bounded owner-scoped first-party assessment; no writer or transport."""
from dataclasses import dataclass, field, replace
import os
import re
from uuid import UUID

from .assistant_pg import _assemble_locked_source
from ..routes.v2.pg_chat import _file_references, _local_source, extract_answer
from ..services.assistant.context import ContextError, MAX_CHUNKS
from ..services.assistant.auto_compose import FIELDS as COMPOSE_FIELDS, compose_intent, local_outline_proof
from ..services.assistant.auto_common_intents import common_intent, local_common_proof
from ..services.assistant.prompt import resolve_effective_locale
from ..services.assistant.validate import (
    _safe_quote_for_text, local_course_overview_excerpt, local_course_overview_scope_end,
    local_course_overview_scope_quote_safe,
)
from ..services.assistant.grade_context import contradicted_grades
from ..services.syllabus_answers import plan, structured_assessment
from ..services.syllabus_evidence import Fact, Passage, References

# Whole-clause forms prove local coverage. Unknown questions can only
# use the separately consented, source-pinned broad route.
_COURSE_OVERVIEW = re.compile(
    r"(?:"
    r"(?:please\s+)?(?:summari[sz]e|describe|explain|outline)\s+(?:(?:this|the)\s+)?"
    r"(?:syllabus|course(?:\s+structure)?)(?:\s*,?\s*(?:including|and)\s+"
    r"(?:the\s+)?(?:main\s+)?(?:topics|learning outcomes)(?:\s+and\s+(?:what i(?:'ll| will) learn|learning outcomes))?)?"
    r"|what (?:are|will we cover in) (?:the )?(?:main )?topics(?: in (?:this|the) course)?"
    r"|(?:кратко\s+)?(?:опиши(?:те)?|расскажи(?:те)?|изложи(?:те)?|объясни(?:те)?)\s+"
    r"(?:о\s+(?:содержании\s+)?курса?|содержание\s+курса|структуру\s+курса|(?:этот\s+)?силлабус)"
    r"(?:,\s*(?:основные\s+)?темы(?:\s+и\s+(?:чему\s+научусь|результаты\s+обучения))?)?"
    r"|(?:пәннің|курстың)\s+(?:мазмұнын|құрылымын)\s+(?:сипатта(?:ңыз)?|түсіндір(?:іңіз)?)"
    r")", re.I,
)
# Positive whole-clause forms mapped to the fields the existing parser
# proves. Broad prose remains partial even if one exact citation exists.
_COMPLETE = {
    "grading": re.compile(
        r"(?:what is (?:the |this )?(?:course )?(?:grade|grading|assessment) breakdown"
        r"|how are (?:the )?(?:points|grades) distributed|(?:the )?(?:grade|grading|assessment) breakdown"
        r"|какая (?:у (?:этого )?курса )?разбалловка|разбалловка(?: по курсу)?"
        r"|как распределяются баллы(?: по курсу)?|(?:пәннің )?бағалау(?: жүйесі)?)", re.I),
    "credits": re.compile(
        r"(?:how many (?:course )?credits(?: is (?:this|the) course(?: worth)?)?"
        r"|сколько (?:обычных |учебных )?кредитов(?: у (?:этого )?курса| у дисциплины| на курсе)?"
        r"|(?:бұл )?курста қанша кредит)", re.I),
    "ects": re.compile(
        r"(?:how many (?:ects credits|credits ects)(?: is (?:this|the) course(?: worth)?)?"
        r"|сколько (?:кредитов ects|ects(?: кредитов)?)"
        r"|(?:бұл )?курста қанша ects(?: кредиті)?)", re.I),
    "instructor": re.compile(
        r"(?:who (?:is (?:the |our )?(?:teacher|instructor|professor)|teaches (?:this|the) course)"
        r"|кто (?:преподаватель|вед[её]т (?:этот )?курс)|(?:бұл )?пәннің оқытушысы кім)", re.I),
    "contact": re.compile(
        r"(?:what is (?:the |our )?(?:teacher|instructor|professor)(?:'s|’s) e-?mail(?: address)?"
        r"|какая (?:почта|электронная почта) преподавателя|оқытушының (?:электрондық )?поштасы қандай)", re.I),
    "exam_weight": re.compile(
        r"(?:how (?:many (?:points|percent)|much) is the final exam worth"
        r"|what is the (?:weight of the final exam|final exam weight)"
        r"|сколько (?:процентов|баллов) (?:да[её]т|за) (?:итоговый|финальный) экзамен)", re.I),
    "midterm_exam_weight": re.compile(
        r"(?:how (?:many (?:points|percent)|much) is the midterm exam worth"
        r"|what is the (?:weight of the midterm exam|midterm exam weight)"
        r"|сколько (?:процентов|баллов) (?:да[её]т|за) промежуточный экзамен)", re.I),
}
_WEEK = re.compile(
    r"(?:what (?:is|are) (?:the )?topics? (?:for|in) week (?P<en>[0-9]{1,2})"
    r"|(?:какая )?тема недели (?P<ru>[0-9]{1,2})"
    r"|(?P<kk>[0-9]{1,2})[- ]аптаның тақырыбы қандай)", re.I,
)
# Exact one-field arithmetic/point-distribution frames within the already
# recognized natural grading grammar. Advice, criteria, whole assessment
# systems and compound requests are deliberately not part of this set.
_WEIGHT_CALCULATION = re.compile(r"(?:how is (?:the )?(?:final |overall )?grade calculated"
    r"|как рассчитывается (?:итоговая |финальная |общая )?оценка"
    r"|балл(?:дар)? қалай (?:есептеледі|бөлінеді))", re.I)
_CLAUSES = re.compile(
    r"[?;!\n]+|(?:,|\s+and|\s+и|\s+және)\s+(?=what\b|how\b|who\b|which\b|"
    r"что\b|как\b|сколько\b|кто\b|какая\b|қанша\b|қандай\b)", re.I,
)


@dataclass(frozen=True, slots=True)
class LocalAssessment:
    outcome: str
    document_id: UUID | None = field(default=None, repr=False)
    source_fingerprint: str | None = field(default=None, repr=False)
    external_eligible: bool = False
    requested: tuple[str, ...] = ()
    covered: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    result: dict | None = field(default=None, repr=False)
    rows: tuple[dict, ...] = field(default=(), repr=False)
    overview_scoped: bool = False
    broad_cf_only: bool = False


def _exact_requirements(question):
    required = []
    for raw in _CLAUSES.split(question.strip()):
        clause = raw.strip(" .,:")
        if not clause:
            continue
        inferred = _WEEK.fullmatch(clause)
        if inferred:
            required.append(f"week:{int(next(n for n in inferred.groups() if n is not None))}")
            continue
        fields = [name for name, pattern in _COMPLETE.items() if pattern.fullmatch(clause)]
        if len(fields) != 1:
            return ()
        required.extend(fields)
    return tuple(dict.fromkeys(required))


def _resolve_document(db, actor, course_id, body):
    """Resolve one existing owned source, never substitute another one."""
    docs = db.execute("""
        SELECT id::text AS document_id,is_syllabus,ingestion_status,source_sha256
        FROM public.documents WHERE owner_key=%s AND course_id=%s AND deleted_at IS NULL
        ORDER BY id LIMIT 31 FOR SHARE
        """, (actor, course_id)).fetchall()
    if len(docs) > 30:
        return None, body.question, "clarify"
    by_id = {row["document_id"]: row for row in docs}
    refs, _ = _file_references(body.question)
    if refs is None:
        return None, body.question, "clarify"
    if body.document_id is not None:
        selected = by_id.get(str(body.document_id))
        if selected is None:
            return None, body.question, "source_ineligible"
        if selected["ingestion_status"] != "ready":
            return selected, body.question, ("processing" if selected["ingestion_status"] in
                                              {"pending", "processing", "uploading"} else "source_ineligible")
    if refs:
        source_id, clean = _local_source(db, actor, course_id, body.question, body.document_id)
        return ((by_id[source_id], clean, None) if source_id in by_id else (None, body.question, "clarify"))
    if body.document_id is not None:
        return by_id[str(body.document_id)], body.question, None
    if not docs:
        return None, body.question, "missing_source"
    syllabi = [row for row in docs if row["is_syllabus"]]
    possible = syllabi or docs
    # With no explicit document/filename request, a sole Ready candidate
    # in the existing preferred set is unambiguous. Other candidates that
    # are still processing cannot supply local evidence yet. Explicit
    # requested/unavailable IDs above never silently substitute.
    ready = [row for row in possible if row["ingestion_status"] == "ready"]
    if len(ready) == 1:
        return ready[0], body.question, None
    if len(possible) != 1:
        return None, body.question, "clarify"
    current = possible[0]
    if current["ingestion_status"] != "ready":
        return current, body.question, ("processing" if current["ingestion_status"] in
                                         {"pending", "processing", "uploading"} else "source_ineligible")
    return current, body.question, None


def _verified_local(result, rows, *, source=None, scope_end=None):
    if not result or result.get("kind") != "grounded" or not 1 <= len(result.get("citations", ())) <= 32:
        return False
    if not isinstance(result.get("text"), str) or not _safe_quote_for_text(re.sub(r"\[\d+\]", "", result["text"])):
        return False
    by_id = {row["chunk_id"]: row for row in rows}
    span_starts = {str(span.chunk_id): span.start for span in source.spans} if source else {}
    if (source is None) != (scope_end is None):
        return False
    for item in result["citations"]:
        row = by_id.get(item["chunk_id"])
        quote = item["quote"]
        if (row is None or row["document_id"] != item["document_id"] or row["page_or_section"] != item["page_or_section"]
                or not _safe_quote_for_text(quote) or quote not in row["quote"]):
            return False
        if scope_end is not None:
            # Same exact R4 front-matter and uniqueness guard as legacy
            # recovery. A later/duplicate heading cannot reopen the scope.
            offset = row["quote"].index(quote)
            if (not local_course_overview_scope_quote_safe(quote)
                    or offset != row["quote"].rfind(quote)
                    or span_starts[item["chunk_id"]] + offset + len(quote) > scope_end):
                return False
    return True


_COMPOSE_INTRO = {
    "en": "Verified excerpts from the selected syllabus (original wording):",
    "ru": "Подтверждённые выдержки из выбранного силлабуса (язык оригинала):",
    "kk": "Таңдалған силлабустың расталған үзінділері (түпнұсқа тілінде):",
}


def _broad_source_clear(source,course_title):
    """Owned source safety is independent of a soft local section boundary."""
    from ..services.assistant.local_natural_answer import source_conflict,broad_identity_clear
    from ..services.assistant.local_focus import _current_scope
    from ..services.assistant.local_explicit_paragraph_grade import native_explicit_grade_prefix_conflict
    from ..services.assistant.local_legacy_grade_shape import recognizable_legacy_grade_layout
    # Whole native manifest and actual source identity, not the local
    # front-matter/schedule boundary length. Retain the explicit native
    # ambiguous grade prefix guard already reviewed on mixed-document cases.
    return (source.coverage=="manifest_verified" and _current_scope(source) is not None
            and not source_conflict(source) and not native_explicit_grade_prefix_conflict(source)
            and not recognizable_legacy_grade_layout(source)
            and broad_identity_clear(source,course_title))


def _broad_allowed(db,actor,active,selected,source,body):
    # The direct/previously used pure renderer helpers have no authenticated
    # runtime transaction. A classification can never acquire broad sender
    # authority from an environment flag alone.
    return bool(db is not None and actor is not None and active is not None
                and os.getenv("SMARTCAMPUS_AUTO_BROAD_CF")=="1" and not body.local_only
                and selected["is_syllabus"] and _broad_source_clear(source,active["course_title"])
                and _possible_cf_consent(db,actor))


def _public_candidate(db,actor,active,selected,source,body):
    # Finite, complete selected-course question only. This is NOT approval:
    # public lanes independently prove exact source rights, consent, region,
    # account, signature and budget. Neither private nor arbitrary input can
    # ever become a public wire. Broad CF fallback keeps original validation.
    if (db is None or actor is None or active is None or body.local_only
            or body.include_recent_context
            or os.getenv("SMARTCAMPUS_AUTO_PUBLIC_ROUTING")!="reviewed-public-fallback-v1"
            or os.getenv("VERCEL")!="1" or os.getenv("VERCEL_ENV")!="production"
            or os.getenv("VERCEL_TARGET_ENV")!="production" or not selected["is_syllabus"] or not _broad_source_clear(source,active["course_title"])):
        return False
    from ..services.assistant.gemini_main_auto import intent_for
    return intent_for(resolve_effective_locale(body.question,body.locale),body.question,public_aliases=True) is not None


def _broad_miss(db,actor,active,selected,source,body,requested):
    if not (_broad_allowed(db,actor,active,selected,source,body)
            or _public_candidate(db,actor,active,selected,source,body)):
        return None
    # Same existing broad CF-only child. The failed local field/outline
    # proof neither upgrades optional provider selection nor changes source.
    return LocalAssessment("not_found",source.document_id,source.fingerprint,True,
                           requested=requested,missing=requested,overview_scoped=True,broad_cf_only=True)


_GRADE_FIELDS=frozenset(("grading","exam_weight","midterm_exam_weight"))


def _grade_detail(question, intent):
    if intent.fields != ("grading",) or intent.unknown:
        return None
    if re.search(r"\b(?:criteria|rubric|критери\w*)\b", question, re.I):
        return "criteria"
    if re.search(r"(?:процентов|%).*\bэкзамен\b", question, re.I):
        return "exam_weight"
    return None


def _exam_percent(source, result, rows):
    # A list of points or a total of 100 does not establish an exam share.
    if not result or not re.search(
        r"^«?(?:final exam(?:ination)?|итоговый экзамен|қорытынды емтихан) *(?:[|—:-] *)?"
        r"\d+(?:[,.]\d+)? *%", result["text"], re.M | re.I
    ):
        return LocalAssessment("not_found", source.document_id, requested=("exam_weight",),
                               missing=("exam_weight",))
    return LocalAssessment("partial", source.document_id, requested=("exam_weight",),
                           covered=("exam_weight",), result=result, rows=rows, overview_scoped=True)


def _supplement(assessment, db, actor, active, selected, source, body):
    """A missing field is not a negative answer from the full syllabus.

    Keep the verified excerpt for terminal recovery. Never convert a source
    hold, a named target, or a changed/contradictory field into permission.
    """
    if (assessment.outcome not in {"partial", "not_found"} or not assessment.missing or body.local_only
            or body.include_recent_context or body.document_id != source.document_id
            or os.getenv("SMARTCAMPUS_AUTO_BROAD_CF") != "1"):
        return assessment
    from ..services.assistant.local_compound import _CHANGE, _GRADE_HOLD
    from ..services.assistant.local_course_objective import objective_status_conflict
    from ..services.assistant.local_natural_intents import natural_intent

    title = active["course_title"]
    prose = " ".join(source.full_text.split())
    if (natural_intent(body.question, title).blocked or plan(body.question, body.locale).target
            or _CHANGE.search(prose) or _GRADE_HOLD.search(prose)
            or _grade_role_conflict(source) or contradicted_grades(source, title)
            or objective_status_conflict(source)
            or not _broad_allowed(db, actor, active, selected, source, body)):
        return assessment
    return replace(assessment, source_fingerprint=source.fingerprint,
                   external_eligible=True, broad_cf_only=True)


def _grade_role_conflict(source,result=None):
    """Existing grade prefix/adjacent-table vetoes on exact cited spans."""
    from ..services.assistant.local_course_root import _blocked_grade_section,_adjacent_grade_role_conflict
    spans={str(span.chunk_id):span for span in source.spans}
    if result is None:
        if _blocked_grade_section(source.full_text):return True
        candidates=source.spans
    else:
        candidates=[]
        for cite in result["citations"]:
            span=spans.get(cite["chunk_id"]); quote=cite["quote"]
            if span is None or not quote or span.excerpt.count(quote)!=1:return True
            if _blocked_grade_section(source.full_text[:span.start+span.excerpt.index(quote)]):return True
            candidates.append(span)
    for span in candidates:
        locator=re.fullmatch(r"((?:table|page):[1-9][0-9]*),row:[1-9][0-9]*",span.locator)
        end=span.end
        if locator:
            prefix=locator[1]+",row:"
            for following in source.spans[span.chunk_index+1:]:
                if not following.locator.startswith(prefix):break
                end=following.end
        if _adjacent_grade_role_conflict(source,end):return True
    return False


def _scoped_current_grade_after_role_hold(source,rows,clean,locale,body,request,fields,scope,course_title):
    """A later unrelated grade-role heading cannot revoke an already proved
    current grade. Recover only the existing independently scoped local
    grade renderer, never the raw typed renderer or delivery eligibility.
    Explicit role/status contradictions and legacy layouts remain held.
    """
    import time
    from ..services.assistant.local_course_root import _task_table_role,_NEGATED_GRADE_DECLARATION,_grade_heading
    from ..services.assistant.local_natural_answer import local_natural_answer,source_conflict,broad_identity_clear
    from ..services.assistant.local_natural_intents import NaturalIntent
    from ..services.assistant.local_noncurrent_section import noncurrent_section_end
    if (fields!=("grading",) or clean!=body.question or request.target
            or source_conflict(source) or not broad_identity_clear(source,course_title)):
        return None
    # Distinguish a standalone later Lab/Credits heading from a direct
    # task-only or negated-table assertion, including adjacent split text.
    # A distant direct assertion may invalidate the earlier literal table.
    lines=tuple(line.strip() for line in source.full_text.splitlines() if line.strip())
    for line in (*lines,*(a+" "+b for a,b in zip(lines,lines[1:]))):
        if _task_table_role(line) or _NEGATED_GRADE_DECLARATION.match(_grade_heading(line)):
            return None
    deadline=time.monotonic()+.3
    if noncurrent_section_end(source,len(source.full_text),lambda:time.monotonic()<deadline)!=len(source.full_text):
        return None
    incomplete=set(); complete_percent=set()
    result,covered=local_natural_answer(source,NaturalIntent(("grading",)),locale,
        course_title=course_title,incomplete_fields=incomplete,complete_percent_fields=complete_percent)
    if (covered!=("grading",) or not _verified_local(result,rows,source=source,scope_end=scope)
            or _grade_role_conflict(source,result)):
        return None
    proved=("grading",) if "grading" in complete_percent and not incomplete else ()
    complete=bool(proved and not body.include_recent_context and
                  (_exact_requirements(clean)==("grading",) or _WEIGHT_CALCULATION.fullmatch(clean.strip(" ?.!"))))
    return LocalAssessment("complete" if complete else "partial",source.document_id,
                           requested=fields,covered=proved,missing=() if proved else fields,
                           result=result,rows=rows,overview_scoped=True)


def _local_grade_before_benign_suffix(source,rows,clean,locale,body,request,fields,course_title):
    """Only independently proved current grade evidence before an original
    benign cutoff. Never imply completeness of the excluded syllabus or
    set fingerprint/external eligibility.
    """
    from hashlib import sha256
    from ..services.assistant.local_grade_prefix import benign_grade_prefix_scope
    from ..services.assistant.local_course_root import local_table_grade_answer
    from ..services.assistant.local_current_percentage import local_current_percent_answer
    if fields!=("grading",) or clean!=body.question or request.target:return None
    scope=benign_grade_prefix_scope(source,course_title)
    if scope is None:return None
    # A proved cutoff is not a route to the excluded section, even if no
    # current grade qualifies. Close this specific grade request locally.
    miss=LocalAssessment("not_found",source.document_id,requested=fields,missing=fields)
    incomplete=set();complete_percent=set()
    answer=local_table_grade_answer(source,locale,course_title,
        incomplete_fields=incomplete,complete_percent_fields=complete_percent)
    if answer is None:
        answer=local_current_percent_answer(source,locale,course_title,allow_partial=True,
            incomplete_fields=incomplete,complete_percent_fields=complete_percent,before_benign_suffix=True)
    if answer is None or answer.kind!="grounded" or not answer.citations:return miss
    # Native proved current assessment values only; never use untyped
    # points, a lexical extract_answer, or unqualified foreign source.
    if "grading" not in incomplete and "grading" not in complete_percent:return miss
    by_id={span.chunk_id:span for span in source.spans};refs=[]
    seen=set()
    for cite in answer.citations:
        span=by_id.get(cite.chunk_id)
        if (span is None or cite.chunk_id in seen or cite.locator!=span.locator
                or not 0<=cite.quote_start<cite.quote_end<=len(span.excerpt)
                or span.start+cite.quote_end>scope):return miss
        quote=span.excerpt[cite.quote_start:cite.quote_end]
        if sha256((span.locator+"\0"+quote).encode()).hexdigest()!=cite.digest:return miss
        seen.add(cite.chunk_id)
        refs.append(dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
                         page_or_section=span.locator,quote=quote))
    caveat={"en":"Only verified course assessment evidence before the later section is shown.",
            "ru":"Показаны только подтверждённые данные оценивания курса до последующего раздела.",
            "kk":"Кейінгі бөлімге дейінгі расталған пән бағалау деректері ғана көрсетілді."}[locale]
    result=dict(kind="grounded",locale=locale,text=answer.text+"\n"+caveat,citations=refs)
    if not _verified_local(result,rows,source=source,scope_end=scope) or _grade_role_conflict(source,result):
        return miss
    complete=bool("grading" in complete_percent and not incomplete and not body.include_recent_context
                  and (_exact_requirements(clean)==("grading",) or _WEIGHT_CALCULATION.fullmatch(clean.strip(" ?.!"))))
    return LocalAssessment("complete" if complete else "partial",source.document_id,
                           requested=fields,covered=fields if complete else (),missing=() if complete else fields,
                           result=result,rows=rows,overview_scoped=True)


def _closed_course_grade_assessment(selected,source,rows,request,scope,course_title):
    """Preserve the standing single-paragraph explicit COURSE assessment
    positive, without restoring arbitrary typed grade scope or legacy PDFs.

    Entire verified source is one physical paragraph: current course-level
    heading, only recognized literal percentages, optional matching total.
    No intervening/suffix text, arbitrary label or foreign/table role.
    """
    from decimal import Decimal
    from ..services.assistant.local_course_root import _course_named_grade_marker,_safe_component_label
    from ..services.grading import WEIGHT,_GRADE_LABELS,_grade_label
    if (source.coverage!="manifest_verified" or scope!=len(source.full_text)
            or len(source.spans)!=1 or source.spans[0].locator!="paragraph:1"):
        return None
    literal=source.spans[0].excerpt
    lines=[line.strip() for line in literal.splitlines() if line.strip()]
    if not 3<=len(lines)<=16 or not _course_named_grade_marker(lines[0]):
        return None
    names=set();weights=[];stated_total=None
    for i,line in enumerate(lines[1:],1):
        match=WEIGHT.fullmatch(line)
        if not match or match[3]!="%" or "|" not in line:return None
        label,value=match[1],Decimal(match[2].replace(",","."))
        key=_grade_label(label)
        if key in {"total","итого"}:
            if i!=len(lines)-1 or value!=100:return None
            stated_total=value
            continue
        category=_GRADE_LABELS.get(key)
        # Previously verified course-level final examination component.
        if category is None and re.fullmatch(r"final exam(?:ination)?:\s*project",key):
            category="exam"
        if (not category or category in names or not 0<value<100
                or not _safe_component_label(label,False)):return None
        names.add(category);weights.append(value)
    total=sum(weights)
    if len(weights)<2 or total>100 or stated_total is not None and total!=stated_total:
        return None
    if stated_total is None and total==100:return None
    typed,coverage=structured_assessment(replace(request,fields=("grading",)),rows,{"ready"},
        course_title=course_title,syllabus_ids={selected["document_id"]})
    if (coverage.covered!=("grading",) or coverage.conflicts or coverage.overflow or coverage.missing
            or coverage.incomplete!=(stated_total is None)
            or not _verified_local(typed,rows,source=source,scope_end=scope)
            or _grade_role_conflict(source,typed)
            or len(re.findall(r"\[\d+\]",typed["text"]))!=len(weights)):
        return None
    return typed,stated_total is not None


def _non_grade_partial(selected,source,rows,request,fields,scope,course_title):
    # Preserve only independently verified current typed non-grade fields.
    typed_fields=tuple(f for f in request.fields if f not in _GRADE_FIELDS and f!="other")
    if not typed_fields or request.target:return None
    typed,coverage=structured_assessment(replace(request,fields=typed_fields),rows,{"ready"},course_title=course_title,
                                         syllabus_ids={selected["document_id"]})
    if coverage.covered and not coverage.conflicts and _verified_local(typed,rows,source=source,scope_end=scope):
        covered=tuple(f for f in fields if f in coverage.covered)
        if covered:
            return LocalAssessment("partial",source.document_id,requested=fields,covered=covered,
                                   missing=tuple(f for f in fields if f not in covered),result=typed,rows=rows,
                                   overview_scoped=True)
    return None


def _compose_assessment(intent, selected, source, rows, body, locale, *, db=None, actor=None, active=None):
    document = source.document_id
    requested = COMPOSE_FIELDS
    if not intent.valid or not selected["is_syllabus"]:
        return LocalAssessment("source_ineligible" if not selected["is_syllabus"] else "clarify",
                               document, requested=requested)
    from ..services.assistant.local_legacy_grade_shape import recognizable_legacy_grade_layout
    proof = local_outline_proof(source)
    grade_hold=(source.coverage=="manifest_verified" and
                (recognizable_legacy_grade_layout(source) or _grade_role_conflict(source)
                 or contradicted_grades(source,(active or {}).get("course_title"))))
    if proof.state in {"legacy", "conflict", "unproved"}:
        # A valid selected-course summary may outgrow the closed outline
        # grammar. Try the same existing broad CF-only route on a hard-safe
        # source with current consent; legacy/actual mixed files still deny.
        if not grade_hold and (miss:=_broad_miss(db,actor,active,selected,source,body,requested)):
            return miss
        return LocalAssessment({"legacy":"legacy_source", "conflict":"conflict", "unproved":"not_found"}[proof.state],
                               document, requested=requested, missing=requested)
    facts=tuple(f for f in proof.facts if not grade_hold or f.field!="grading")
    if not facts:return LocalAssessment("not_found",document,requested=requested,missing=requested)
    refs = References(rows)
    output = [_COMPOSE_INTRO[locale]]
    for fact in facts:
        row = dict(rows[fact.span_index], quote=fact.line)
        marked = refs.mark(Fact(f"«{fact.line}»", (Passage(fact.line, (row,)),)))
        if not marked:
            return LocalAssessment("not_found", document, requested=requested, missing=requested)
        output.append(marked)
    result = dict(kind="grounded", locale=locale, text="\n".join(output), citations=refs.items)
    if not _verified_local(result, rows, source=source, scope_end=proof.scope_end):
        return LocalAssessment("not_found", document, requested=requested, missing=requested)
    covered = tuple(name for name in requested if any(fact.field == name for fact in facts))
    missing = tuple(name for name in requested if name not in covered)
    # Verbatim facts can complete an exact requested outline, not a request
    # to explain naturally. For incomplete proof, only a fully scoped
    # current document may become one child, using the unchanged native
    # consent, eligibility, reserve and publication. No recent-context egress
    # is needed by a self-contained explicit outline.
    complete = proof.complete and not grade_hold and intent.kind == "summary"
    eligible = not complete and not grade_hold and proof.external_scope and not body.local_only and not body.include_recent_context
    return LocalAssessment("complete" if complete else "partial", document,
                           source.fingerprint if eligible else None, eligible, requested, covered, missing,
                           result, rows, overview_scoped=True)


def _common_local_rescue(intent,source,rows,course_title):
    """Useful local field proof is independent of a closed full outline.

    A long actual syllabus may contain separate later assessment/schedule
    sections and multiple objectives, which cannot establish the P1 full
    outline but need not invalidate an independently verified local field.
    Use the reviewed local evidence reader, not the model, previous history
    or lexical ranking. A real source conflict or absent/changed manifest
    still denies; this path does not authorize even one external child.
    """
    if intent.topic not in {"overview","grading"} or source.coverage!="manifest_verified":
        return None
    from ..services.assistant.local_natural_answer import local_natural_answer,source_conflict
    from ..services.assistant.local_natural_intents import NaturalIntent
    from ..services.assistant.local_focus import _current_scope

    scope=_current_scope(source)
    if scope is None or source_conflict(source,local_prefix=True):
        return None
    requested=(intent.topic,)
    incomplete=set()
    result,covered=local_natural_answer(source,NaturalIntent(requested),intent.language,
                                        course_title=course_title,incomplete_fields=incomplete)
    if covered!=requested or not _verified_local(result,rows,source=source,scope_end=scope):
        return None
    return LocalAssessment("partial",source.document_id,requested=requested,
                           covered=tuple(f for f in covered if f not in incomplete),
                           missing=tuple(f for f in requested if f in incomplete),
                           result=result,rows=rows,overview_scoped=True)


def _common_assessment(intent, selected, source, rows, body, *, db=None, actor=None, active=None):
    document = source.document_id
    requested = (intent.topic,)
    if not selected["is_syllabus"]:
        return LocalAssessment("source_ineligible",document,requested=requested)
    if intent.topic == "objective" and intent.exact_field and source.coverage == "manifest_verified":
        from ..services.assistant.local_course_objective import objective_status_conflict
        if objective_status_conflict(source):
            return LocalAssessment("conflict", document, requested=requested, missing=requested)
    proof = local_common_proof(source,intent)
    if intent.topic == "objective" and intent.exact_field and proof.state in {"unproved", "conflict"}:
        from ..services.assistant.local_course_objective import local_course_objective

        objective = local_course_objective(source, intent.language, active["course_title"] if active is not None else "")
        if objective is not None and _verified_local(objective.result, rows, source=source, scope_end=objective.scope_end):
            return LocalAssessment("partial", document, requested=requested, missing=requested,
                                   result=objective.result, rows=rows, overview_scoped=True)
        return LocalAssessment("conflict" if proof.state == "conflict" else "not_found",
                               document, requested=requested, missing=requested)
    if proof.state in {"unproved","conflict"}:
        # Closed compound-outline conflict does not itself demonstrate a
        # wrong course for this separately evidenced field. Full provider
        # admission remains blocked exactly as before; only a fresh
        # independently scoped local answer may be published.
        if local:=_common_local_rescue(intent,source,rows,active["course_title"] if active is not None else ""):
            return local
    if intent.topic=="grading" and not proof.complete and proof.state not in {"legacy","conflict"}:
        # A positively headed, literal but incomplete set of percentages is
        # useful first-party evidence, not a reason to call another sender.
        local=_common_local_rescue(intent,source,rows,active["course_title"] if active is not None else "")
        if local is not None and "grading" in local.missing:
            return local
    if proof.state == "unproved" and intent.topic == "overview":
        from .assistant_local_fallback import exact_generic_overview_request

        # Preserve only the preexisting independently reviewed R4 literal
        # rescue for generic aliases already supported before this change.
        # No P1 whole-course proof -> no new child, no second renderer,
        # no new hierarchy inference. Conflict/legacy never enter here.
        if exact_generic_overview_request(body.question,intent.language):
            excerpt = local_course_overview_excerpt(source)
            if excerpt is not None:
                index, quote = excerpt
                result = dict(kind="grounded", locale=intent.language, text=f"«{quote}» [1]",
                              citations=[dict(rows[index],quote=quote)])
                if _verified_local(result,rows,source=source,scope_end=proof.scope_end):
                    return LocalAssessment("partial",document,requested=requested,missing=requested,
                                           result=result,rows=rows,overview_scoped=True)
    if proof.state in {"legacy","conflict","unproved"}:
        if miss:=_broad_miss(db,actor,active,selected,source,body,requested):
            return miss
        return LocalAssessment({"legacy":"legacy_source","conflict":"conflict","unproved":"not_found"}[proof.state],
                               document,requested=requested,missing=requested)
    refs = References(rows)
    locale = intent.language
    output = [_COMPOSE_INTRO[locale]]
    for fact in proof.facts:
        row = dict(rows[fact.span_index],quote=fact.line)
        marked = refs.mark(Fact(f"«{fact.line}»",(Passage(fact.line,(row,)),)))
        if not marked:
            return LocalAssessment("not_found",document,requested=requested,missing=requested)
        output.append(marked)
    result = dict(kind="grounded",locale=locale,text="\n".join(output),citations=refs.items)
    if not _verified_local(result,rows,source=source,scope_end=proof.scope_end):
        return LocalAssessment("not_found",document,requested=requested,missing=requested)
    eligible = proof.external_scope and not body.local_only and not body.include_recent_context
    # This private classification has the same source proof and exact
    # local result preservation as P1; no fallback lexical rerender.
    return LocalAssessment("complete" if proof.complete else "partial",document,
                           source.fingerprint if eligible else None,eligible,requested,
                           requested if proof.complete else (),() if proof.complete else requested,
                           result,rows,overview_scoped=True)


def _possible_cf_consent(db, actor):
    # A cheap negative precheck for new broad Auto only. Actual current
    # signed recipient notice/consent epoch, provider policy and native
    # reserve/mark remain independently required by the existing service.
    row=db.execute("""
        SELECT EXISTS (
          SELECT 1 FROM smartcampus_private.assistant_consents c
          JOIN smartcampus_private.assistant_provider_policy p ON p.recipient_id=c.recipients[1]
          JOIN smartcampus_private.assistant_config cfg ON cfg.config_key=1
          WHERE c.owner_key=%s AND c.revoked_at IS NULL AND cardinality(c.recipients)=1
            AND p.provider='cloudflare' AND p.model='@cf/zai-org/glm-4.7-flash' AND p.operator='cloudflare'
            AND p.approved AND p.verified_free AND p.privacy_verified AND p.account_verified
            AND p.valid_until>clock_timestamp()
            AND (cfg.rollout='all' OR (cfg.rollout='allowlist' AND EXISTS (
                 SELECT 1 FROM smartcampus_private.assistant_allowlist a
                 WHERE a.owner_key=c.owner_key AND a.expires_at>clock_timestamp())))
        ) AS ok
        """,(actor,)).fetchone()
    return bool(row and row["ok"] is True)


def _natural_assessment(db,actor,active,selected,source,rows,body,clean,locale,request):
    from ..services.assistant.local_natural_intents import natural_intent
    from ..services.assistant.local_natural_answer import local_natural_answer,source_conflict,broad_identity_clear
    from ..services.assistant.local_focus import _current_scope

    broad=os.getenv("SMARTCAMPUS_AUTO_BROAD_CF")=="1" and not body.local_only
    intent=natural_intent(clean,active["course_title"])
    detail = _grade_detail(clean, intent)
    # First-party literal related-topic search, not broader egress authority.
    # For an otherwise unknown single question, a strong current-source hit
    # is useful as a partial answer even without consent/capacity. The same
    # read-only assessment is reused by native accounted terminal recovery.
    recognized_literal=False
    literal_query=False
    if (intent.unknown and not intent.fields and not intent.blocked
            and clean==body.question and selected["is_syllabus"]):
        from ..services.assistant.local_question_excerpt import general_topic_question,selected_question_excerpt
        recognized_literal=general_topic_question(clean,locale,active["course_title"])
        literal_query=recognized_literal and not body.include_recent_context and not request.target
        checked=(selected_question_excerpt(source,question=clean,locale=locale,
            document_id=source.document_id,course_title=active["course_title"])
            if literal_query else None)
        if checked is not None:
            by_id={str(span.chunk_id):span for span in source.spans}
            by_row={row["chunk_id"]:row for row in rows}
            result=dict(kind="grounded",locale=locale,text=checked.text,citations=[
                dict(by_row[str(c.chunk_id)],quote=by_id[str(c.chunk_id)].excerpt[c.quote_start:c.quote_end])
                for c in checked.citations])
            if _verified_local(result,rows,source=source,scope_end=_current_scope(source)):
                return LocalAssessment("partial",source.document_id,requested=("other",),missing=("other",),
                                       result=result,rows=rows,overview_scoped=True)
    if recognized_literal and source.coverage=="manifest_verified":
        # A local reference/history scope miss is not authorization to send
        # that same qualifying section to the broad CF child, even with
        # current consent or the optional recent-context toggle. Preserve
        # unrelated broad-miss policies and ordinary unqualified sources.
        import time
        from ..services.assistant.local_noncurrent_section import noncurrent_section_end
        limit=time.monotonic()+.3
        if noncurrent_section_end(source,len(source.full_text),lambda:time.monotonic()<limit)!=len(source.full_text):
            return LocalAssessment("not_found",source.document_id,requested=("other",),missing=("other",))
    if not intent.fields and not broad and not intent.blocked and not literal_query:
        return None  # prior Auto behavior outside the new recognized frames
    document=source.document_id
    if intent.blocked or clean!=body.question:
        return LocalAssessment("clarify",document)
    if not selected["is_syllabus"]:
        return LocalAssessment("source_ineligible",document)
    if source.coverage!="manifest_verified":
        return LocalAssessment("legacy_source",document)
    scope=_current_scope(source)
    if source_conflict(source,local_prefix=True) or scope is None:
        return LocalAssessment("conflict",document)
    requested=intent.fields+(("other",) if intent.unknown or not intent.fields else ())
    incomplete=set();complete_percent=set()
    result,covered=local_natural_answer(source,intent,locale,course_title=active["course_title"],
                                        incomplete_fields=incomplete,complete_percent_fields=complete_percent)
    if not _verified_local(result,rows,source=source,scope_end=scope):
        result,covered=None,()
    if detail == "exam_weight":
        assessment = _exam_percent(source, result, rows)
        return _supplement(assessment, db, actor, active, selected, source, body)
    if result and detail == "criteria":
        # Published point values alone do not establish qualitative criteria.
        # Retain them as evidence, including when the provider is unavailable.
        partial = LocalAssessment("partial", document, requested=("grading", "criteria"),
                                  covered=() if incomplete else covered,
                                  missing=("grading", "criteria") if incomplete else ("criteria",),
                                  result=result, rows=rows, overview_scoped=True)
        return _supplement(partial, db, actor, active, selected, source, body)
    if result and incomplete:
        # Only the new independently verified incomplete percentage/table
        # evidence takes this local-only branch. Never turn its field into
        # a complete claim or an external-admission signal.
        proved=tuple(f for f in covered if f not in incomplete)
        return LocalAssessment("partial",document,requested=requested,covered=proved,
                               missing=tuple(f for f in requested if f not in proved),
                               result=result,rows=rows,overview_scoped=True)
    # The typed plan already understands ordinary phrasing that a natural
    # alias may not. Preserve independently scoped non-grading typed facts
    # (e.g. credits) before broad unknown. A new generic grading fallback
    # must not infer grade units from an arbitrary numeric academic table:
    # the independently proved local natural grading lane above is the
    # authority for grading here, or the existing consented CF-only child.
    # Prior closed/exact grading routes remain unchanged.
    planned_fields=tuple(f for f in request.fields if f!="other")
    typed_fields=tuple(f for f in planned_fields if f!="grading")
    # A verified instructor contact in front matter does not require
    # permission to send the whole file (which can include a later example).
    from ..services.assistant.local_student_evidence import _scope as student_scope
    contact = (typed_fields == ("contact",) and not intent.fields and clean == body.question
               and re.fullmatch(r"как (?:мне )?связаться с преподавателем[.?!]*", clean, re.I)
               and student_scope(source, active["course_title"]))
    if (not result and typed_fields and not request.target
            and (contact or _broad_source_clear(source,active["course_title"]))):
        typed,coverage=structured_assessment(replace(request,fields=typed_fields),rows,{"ready"},course_title=active["course_title"],
                                              syllabus_ids={str(document)})
        if (coverage.covered and not coverage.conflicts and
                _verified_local(typed,rows,source=source,scope_end=scope)):
            result,covered=typed,coverage.covered
            requested=tuple(dict.fromkeys((*intent.fields,*planned_fields)))
            # The typed parser knows e.g. credits, but may silently drop
            # another free-form clause. Keep its evidence for local recovery.
            extra = intent.unknown and len([p for p in _CLAUSES.split(clean) if p.strip(" .,:")]) > 1
            if extra:
                requested += ("other",)
            partial = LocalAssessment("partial",document,requested=requested,covered=covered,
                                      missing=tuple(f for f in requested if f not in covered),
                                      result=result,rows=rows,overview_scoped=True)
            if extra and partial.missing == ("other",):
                return _supplement(partial, db, actor, active, selected, source, body)
            return partial
    # A single positively proved grade, topic or assignment quick action
    # is useful without sending the full private syllabus externally. The
    # renderer explicitly labels schedule examples/assessment components
    # as partial rather than promising an exhaustive list. Compound or
    # unknown requests, or a genuine miss, retain their existing eligible
    # provider path and all current consent/scope/budget checks.
    if (result and intent.fields in {("grading",),("topics",),("assignments",)}
            and covered==intent.fields and not intent.unknown):
        # A positively proved complete percentage sum answers the narrowly
        # requested calculation/distribution, not eligibility, rubric or
        # the whole assessment policy. This branch was already local-only:
        # keep its unchanged no-fingerprint/no-egress decision.
        complete=(requested==("grading",) and "grading" in complete_percent
                  and not body.include_recent_context and not request.target
                  and _WEIGHT_CALCULATION.fullmatch(clean.strip(" ?.!")) is not None)
        return LocalAssessment("complete" if complete else "partial",document,requested=requested,covered=covered,
                               result=result,rows=rows,overview_scoped=True)
    # A conversational request asking what this course covers/teaches is
    # satisfied for now by a positively scoped, directly quoted description.
    # Do not claim a full syllabus summary or subjective benefits. Explicit
    # compound/unknown clauses and a missing description still fall through
    # to the existing consented, metered route (if genuinely eligible).
    if result and intent.brief_overview and covered==("overview",):
        return LocalAssessment("partial",document,requested=requested,covered=covered,
                               result=result,rows=rows,overview_scoped=True)
    # The local span boundary may be an ordinary lab/schedule heading, not
    # a conflicting course identity. Actual mixed identifiers and unsafe
    # source remain hard stops in the independent broad precheck.
    # Preserve the prior useful local result when every requested field
    # is already independently covered within a safe current-course prefix.
    # The relaxed soft-layout broad path is for actual missing evidence,
    # not an extra model request solely because a later section exists.
    scoped_local_complete=(bool(result) and scope<len(source.full_text)
                           and bool(requested) and set(requested)<=set(covered))
    eligible=(broad and not scoped_local_complete and bool(intent.fields or intent.unknown) and
              _broad_allowed(db,actor,active,selected,source,body))
    return LocalAssessment("partial" if result else "not_found",document,
              source.fingerprint if eligible else None,eligible,requested,covered,
              tuple(k for k in requested if k not in covered),result,rows if result else (),
              overview_scoped=True,broad_cf_only=eligible)


def _compound_local(source, rows, body, clean, title):
    from ..services.assistant.local_compound import compound_answer, disputed_document
    if disputed_document(source):
        return LocalAssessment("clarify", source.document_id)
    if clean != body.question:
        return None
    from ..services.assistant.local_compound import _front, compose_fields, requested_fields
    from ..services.assistant.local_assessment_excerpt import assessment_excerpt
    from ..services.assistant.local_focus import _current_scope
    locale = resolve_effective_locale(clean, body.locale)
    fields = requested_fields(clean, title)
    from ..services.assistant.local_student_plan import student_plan
    from ..services.assistant.local_student_evidence import student_answer, restricted_student_source
    student_fields = student_plan(clean, title)
    if "attendance" in fields or "attendance" in student_fields:
        from ..services.assistant.local_student_evidence import attendance_conflict
        if attendance_conflict(source):
            return LocalAssessment("conflict", source.document_id, requested=fields, missing=fields)
    if body.include_recent_context:
        return None
    if fields == ("objective",):
        from ..services.assistant.local_course_objective import objective_status_conflict
        if objective_status_conflict(source):
            return LocalAssessment("conflict", source.document_id, requested=fields, missing=fields)
    if restricted_student_source(source, title, student_fields):
        return LocalAssessment("clarify", source.document_id, requested=student_fields, missing=student_fields)
    proof = verified_grade = None
    from ..services.assistant.local_natural_intents import natural_intent
    intent = natural_intent(clean, title)
    detail = _grade_detail(clean, intent)
    if detail == "criteria":
        fields = ("grading", "criteria")
    if (body.document_id and str(body.document_id) == str(source.document_id) and "grading" in fields
            and set(fields) <= {"grading", "objective", "overview", "midterm", "exam_date", "criteria"}
            and (len(fields)>1 or _exact_requirements(clean)==("grading",)
                 or intent.fields == ("grading",) and not intent.unknown
                 or _WEIGHT_CALCULATION.fullmatch(clean.strip(" ?.!"))
                 or clean.strip(" ?.!").casefold() in {"пән қалай бағаланады", "how is this course graded",
                     "как оценивается курс", "разбалловка по предмету"})):
        current = assessment_excerpt(source, title, locale)
        if current:
            name, excerpt = current
            if (_verified_local(excerpt, rows, source=source, scope_end=_current_scope(source,contact_column=True))
                    and not _grade_role_conflict(source, excerpt)):
                if detail == "exam_weight":
                    return _exam_percent(source, excerpt, rows)
                verified_grade = excerpt
                lines = _front(source, name) or []
                proof = compose_fields(source, fields, locale, name, lines, " ".join(source.full_text.split()),
                                       excerpt=excerpt)
    if not proof:
        proof = compound_answer(source, clean, locale, title)
    if student_fields and (not proof or proof[2]):
        if (not proof and len(student_fields)>1 and body.document_id
                and set(student_fields).intersection({"grading", "exam_weight"})):
            from ..services.assistant.local_natural_answer import local_natural_answer
            from ..services.assistant.local_natural_intents import NaturalIntent
            table = assessment_excerpt(source, title, locale) if "exam_weight" in student_fields else None
            grade, _ = ((table[1], None) if table else
                        local_natural_answer(source, NaturalIntent(("grading",)), locale, course_title=title))
            if (grade and _verified_local(grade, rows, source=source, scope_end=_current_scope(source, contact_column=bool(table)))
                    and not _grade_role_conflict(source, grade) and not contradicted_grades(source, title)):
                verified_grade = grade
        candidate = student_answer(source, title, student_fields, locale, excerpt=verified_grade)
        if candidate and (not proof or set(proof[1]) < set(candidate[1])) and _verified_local(candidate[3], rows):
            proof = candidate
    if not proof:
        return None
    fields, covered, missing, result = proof
    if _verified_local(result, rows):
        return LocalAssessment("partial", source.document_id, requested=fields, covered=covered,
                               missing=missing, result=result, rows=rows)
    return None


def evaluate_local(db, actor, active, body):
    """Bounded read-only assessment; caller controls any later write or send."""
    selected, clean, source_error = _resolve_document(db, actor, active["course_id"], body)
    document = UUID(selected["document_id"]) if selected else None
    if source_error:
        return LocalAssessment(source_error, document)
    records = db.execute("""
        SELECT id::text AS chunk_id,document_id::text,chunk_index,locator,excerpt
        FROM public.document_chunks WHERE owner_key=%s AND document_id=%s
          AND deleted_at IS NULL ORDER BY chunk_index LIMIT %s FOR SHARE
        """, (actor, document, MAX_CHUNKS + 1)).fetchall()
    if not records or len(records) > MAX_CHUNKS:
        return LocalAssessment("source_ineligible", document)
    try:
        source = _assemble_locked_source(db, actor, document, records, selected["source_sha256"])
    except ContextError:
        # Broken manifest is not silently reclassified as verified.
        return LocalAssessment("source_ineligible", document)
    rows = tuple(dict(document_id=selected["document_id"], chunk_id=str(span.chunk_id),
                      page_or_section=span.locator, quote=span.excerpt) for span in source.spans)
    from ..services.assistant.local_course_root import catalogue_identity_conflict
    if catalogue_identity_conflict(source):
        return LocalAssessment("conflict",document)
    if selected["is_syllabus"]:
        compound = _compound_local(source, rows, body, clean, active["course_title"])
        if compound:
            # A missing qualitative field may need the full document.
            # Never lift an unproved date, grade or identity hold.
            if compound.missing and set(compound.missing) <= {
                "topics", "overview", "objective", "outcomes", "assignments", "criteria",
                "guidance", "priorities"
            }:
                return _supplement(compound, db, actor, active, selected, source, body)
            return compound
    locale = resolve_effective_locale(clean, body.locale)
    from ..services.assistant.local_final_exam_schedule import final_exam_schedule_intent, selected_final_exam_schedule
    exam_schedule = final_exam_schedule_intent(clean)
    if exam_schedule is not None:
        # Temporal intent cannot fall through to lexical exam-weight hits
        # or a provider. Calendar proof is scoped and local-only.
        requested = ("final_exam_schedule",)
        if exam_schedule == "blocked" or clean != body.question:
            return LocalAssessment("clarify", document, requested=requested, missing=requested)
        if not selected["is_syllabus"]:
            return LocalAssessment("source_ineligible", document, requested=requested, missing=requested)
        if source.coverage != "manifest_verified":
            return LocalAssessment("legacy_source", document, requested=requested, missing=requested)
        proof = selected_final_exam_schedule(source, question=clean, locale=locale,
                                             document_id=document, course_title=active["course_title"])
        if proof is not None:
            from ..services.assistant.local_focus import _current_scope
            cite, = proof.citations
            span = next(s for s in source.spans if s.chunk_id == cite.chunk_id)
            row = next(r for r in rows if r["chunk_id"] == str(cite.chunk_id))
            result = dict(kind="grounded", locale=locale, text=proof.text, citations=[
                dict(row, quote=span.excerpt[cite.quote_start:cite.quote_end])])
            scope = _current_scope(source)
            if scope is not None and _verified_local(result, rows, source=source, scope_end=scope):
                return LocalAssessment("partial", document, requested=requested, missing=requested,
                                       result=result, rows=rows, overview_scoped=True)
        return LocalAssessment("not_found", document, requested=requested, missing=requested)
    from ..services.assistant.local_named_deadline import named_prototype_deadline_question, selected_prototype_deadline
    if named_prototype_deadline_question(clean):
        # Named submission requests must never fall back to the generic
        # course cutoff, lexical dates, previous answer or a new child.
        requested=("deadlines",)
        if clean!=body.question or plan(clean,locale).target:
            return LocalAssessment("clarify",document,requested=requested,missing=requested)
        # The complete named target is self-contained. An optional recent
        # context toggle supplies no facts: no history read/use or egress.
        if not selected["is_syllabus"]:
            return LocalAssessment("source_ineligible",document,requested=requested,missing=requested)
        if source.coverage!="manifest_verified":
            return LocalAssessment("legacy_source",document,requested=requested,missing=requested)
        proof=selected_prototype_deadline(source,question=clean,locale=locale,
                                          document_id=document,course_title=active["course_title"])
        if proof is not None:
            from ..services.assistant.local_focus import _current_scope
            answer,complete=proof
            cite,=answer.citations
            span=next(s for s in source.spans if s.chunk_id==cite.chunk_id)
            row=next(r for r in rows if r["chunk_id"]==str(cite.chunk_id))
            result=dict(kind="grounded",locale=locale,text=answer.text,citations=[
                dict(row,quote=span.excerpt[cite.quote_start:cite.quote_end])])
            scope=_current_scope(source)
            if scope is not None and _verified_local(result,rows,source=source,scope_end=scope):
                return LocalAssessment("complete" if complete else "partial",document,requested=requested,
                    covered=requested if complete else (),missing=() if complete else requested,
                    result=result,rows=rows,overview_scoped=True)
        return LocalAssessment("not_found",document,requested=requested,missing=requested)
    from ..services.assistant.local_broad_deadline import broad_deadline_question, selected_broad_deadline
    if broad_deadline_question(clean):
        # Exact self-contained schedule request: this lane neither reads
        # history nor asks a provider, including on a scoped evidence miss.
        requested = ("deadlines",)
        if clean != body.question:
            return LocalAssessment("clarify", document, requested=requested, missing=requested)
        if not selected["is_syllabus"]:
            return LocalAssessment("source_ineligible", document, requested=requested, missing=requested)
        if source.coverage != "manifest_verified":
            return LocalAssessment("legacy_source", document, requested=requested, missing=requested)
        proof = selected_broad_deadline(source, question=clean, locale=locale,
                                        document_id=document, course_title=active["course_title"])
        if proof is not None:
            from ..services.assistant.local_focus import _current_scope

            cite, = proof.citations
            span = next(s for s in source.spans if s.chunk_id == cite.chunk_id)
            row = next(r for r in rows if r["chunk_id"] == str(cite.chunk_id))
            result = dict(kind="grounded", locale=locale, text=proof.text, citations=[
                dict(row, quote=span.excerpt[cite.quote_start:cite.quote_end])])
            scope = _current_scope(source)
            if scope is not None and _verified_local(result, rows, source=source, scope_end=scope):
                return LocalAssessment("partial", document, requested=requested, missing=requested,
                                       result=result, rows=rows, overview_scoped=True)
        return LocalAssessment("not_found", document, requested=requested, missing=requested)
    compose = compose_intent(body.question)
    if compose is not None:
        # Raw full match: a filename removed by a local selector cannot
        # conceal unrelated text/instructions in the eventual child input.
        if clean != body.question:
            return LocalAssessment("clarify", document)
        return _compose_assessment(compose,selected,source,rows,body,locale,db=db,actor=actor,active=active)
    if clean != body.question and compose_intent(clean) is not None:
        return LocalAssessment("clarify", document)
    # Compose has its own independently proved field scope above; do not
    # blanket-veto its valid non-grade prefix because it requests grading.
    grade_scope=None
    if selected["is_syllabus"] and source.coverage=="manifest_verified":
        from ..services.assistant.local_legacy_grade_shape import recognizable_legacy_grade_layout
        from ..services.assistant.local_natural_intents import natural_intent,NaturalIntent
        from ..services.assistant.local_natural_answer import source_conflict,local_natural_answer,broad_identity_clear
        from ..services.assistant.local_focus import _current_scope
        common_check=common_intent(clean)
        planned=plan(clean,locale)
        fields=tuple(dict.fromkeys((*_exact_requirements(clean),*planned.fields,
            *natural_intent(clean,active["course_title"]).fields,*((common_check.topic,) if common_check else ()))))
        if set(fields)&_GRADE_FIELDS:
            grade_scope=_current_scope(source)
            if grade_scope is not None and (grade_scope<len(source.full_text) or source_conflict(source,local_prefix=True)):
                if local:=_local_grade_before_benign_suffix(source,rows,clean,locale,body,planned,fields,active["course_title"]):
                    return local
            if grade_scope is None or source_conflict(source,local_prefix=True):
                return LocalAssessment("conflict",document,requested=fields,missing=fields)
            legacy_hold=recognizable_legacy_grade_layout(source)
            if legacy_hold or _grade_role_conflict(source) or contradicted_grades(source,active["course_title"]):
                if not legacy_hold and (local:=_scoped_current_grade_after_role_hold(
                        source,rows,clean,locale,body,planned,fields,grade_scope,active["course_title"])):
                    return local
                # No new legacy literal grant or grade/child on contradicted
                # hierarchy. Independent non-grade fields may still help.
                if local:=_non_grade_partial(selected,source,rows,planned,fields,grade_scope,active["course_title"]):
                    return local
                return LocalAssessment("not_found",document,requested=fields,missing=fields)
    common = common_intent(body.question)
    if (common is None and os.getenv("SMARTCAMPUS_AUTO_PUBLIC_ROUTING")=="reviewed-public-fallback-v1"
            and os.getenv("VERCEL")=="1" and os.getenv("VERCEL_ENV")=="production"
            and os.getenv("VERCEL_TARGET_ENV")=="production"):
        from ..services.assistant.gemini_main_auto import _PUBLIC_NATURAL_ALIASES, intent_for
        from ..services.assistant.auto_common_intents import CommonIntent
        value=body.question.strip(" ").casefold().rstrip(".?!")
        if value in _PUBLIC_NATURAL_ALIASES.get(locale,{}):
            topic=intent_for(locale,body.question,public_aliases=True)
            if topic=="overview":
                common=CommonIntent(topic,locale,False)
    if common is not None:
        if clean != body.question:
            return LocalAssessment("clarify",document)
        return _common_assessment(common,selected,source,rows,body,db=db,actor=actor,active=active)
    if clean != body.question and common_intent(clean) is not None:
        return LocalAssessment("clarify",document)
    local_body = body.model_copy(update={"locale": locale, "question": clean})
    request = replace(plan(clean, locale), locale=locale)
    required = _exact_requirements(clean)
    if required and set(request.fields) <= set(required):
        request = replace(request, fields=required)
    from .assistant_local_fallback import exact_generic_overview_request

    explicit_overview = bool(_COURSE_OVERVIEW.fullmatch(clean.strip(" ?.!")))
    exact_generic = exact_generic_overview_request(clean, locale)
    # Existing verified exact/P1/common routes have priority unchanged.
    # New natural generic speech is local-first/CF-only, never a new
    # approximate match against an optional provider intent catalogue.
    if not required and not explicit_overview:
        natural=_natural_assessment(db,actor,active,selected,source,rows,body,clean,locale,request)
        if natural is not None:
            return natural
    if (explicit_overview or exact_generic) and not request.fields:
        request = replace(request, fields=("overview",))
    is_overview = explicit_overview or exact_generic or "overview" in request.fields
    scope_end = None
    if is_overview:
        # Use the already-reviewed R4 source scope before either renderer
        # or external admission, not a second hierarchy/heading heuristic.
        if not selected["is_syllabus"]:
            return LocalAssessment("source_ineligible", document, requested=request.fields)
        if source.coverage != "manifest_verified":
            return LocalAssessment("legacy_source", document, requested=request.fields)
        scope_end = local_course_overview_scope_end(source)
        if scope_end is None:
            return LocalAssessment("conflict", document, requested=request.fields)
    if "grading" in required and grade_scope is not None:
        incomplete=set(); complete_percent=set()
        result,covered=local_natural_answer(source,NaturalIntent(("grading",)),locale,
            course_title=active["course_title"],incomplete_fields=incomplete,complete_percent_fields=complete_percent)
        if (covered==("grading",) and _verified_local(result,rows,source=source,scope_end=grade_scope)
                and not _grade_role_conflict(source,result)):
            proved=("grading",) if "grading" in complete_percent and not incomplete else ()
            missing=tuple(f for f in required if f not in proved)
            return LocalAssessment("complete" if not missing else "partial",document,requested=required,
                covered=proved,missing=missing,result=result,rows=rows,overview_scoped=True)
        if proof:=_closed_course_grade_assessment(selected,source,rows,request,grade_scope,active["course_title"]):
            result,complete=proof
            proved=("grading",) if complete else ()
            missing=tuple(f for f in required if f not in proved)
            return LocalAssessment("complete" if not missing else "partial",document,requested=required,
                                   covered=proved,missing=missing,result=result,rows=rows,overview_scoped=True)
        if local:=_non_grade_partial(selected,source,rows,request,tuple(required),grade_scope,active["course_title"]):
            return local
        miss = LocalAssessment("not_found",document,requested=required,missing=required)
        # No parseable grade evidence at all: consult the same CF-only
        # route as a natural grade question. Never reinterpret a rejected
        # numeric table as permission to infer units or override totals.
        if (required == ("grading",) and clean == body.question
                and not re.search(r"\d\s*%|\|\s*\d|\b\d+\s*(?:points?|marks?|балл\w*|ұпай)\b",
                                  source.full_text, re.I)):
            return _supplement(miss, db, actor, active, selected, source, body)
        return miss
    typed, coverage = structured_assessment(request, rows, {"ready"}, course_title=active["course_title"],
                                            syllabus_ids={selected["document_id"]} if selected["is_syllabus"] else set())
    safe = _verified_local(typed, rows, source=source if is_overview or grade_scope is not None else None,
                           scope_end=scope_end if is_overview else grade_scope)
    if grade_scope is not None:
        if (not broad_identity_clear(source,active["course_title"])
                or grade_scope!=len(source.full_text) or _grade_role_conflict(source,typed if safe else None)):
            if local:=_non_grade_partial(selected,source,rows,request,tuple(request.fields),grade_scope,active["course_title"]):
                return local
            return LocalAssessment("not_found",document,requested=request.fields,missing=request.fields)
    if coverage.conflicts:
        return LocalAssessment("conflict", document, requested=request.fields, covered=coverage.covered,
                               missing=coverage.missing)
    if (safe and selected["is_syllabus"] and required and set(required) == set(request.fields)
            and set(coverage.covered) == set(required) and not coverage.incomplete and not coverage.overflow
            and not coverage.missing):
        return LocalAssessment("complete", document, requested=request.fields, covered=coverage.covered,
                               result=typed, rows=rows)
    if (required==("grading",) and selected["is_syllabus"] and source.coverage=="manifest_verified"
            and not body.include_recent_context and not request.target and clean==body.question):
        # Exact single grading queries bypass the natural-intent path above.
        # Preserve the SAME narrow verified partial evidence rather than
        # treating an incomplete published set as an external-only miss.
        from ..services.assistant.auto_common_intents import CommonIntent
        local=_common_local_rescue(CommonIntent("grading",locale,False),source,rows,active["course_title"])
        if local is not None and "grading" in local.missing:
            return local
    if not safe and is_overview:
        if (explicit_overview or exact_generic) and not request.target:
            # R4 literal rescue only, never loose lexical hits for a
            # generic course overview or an unproved selected course.
            excerpt = local_course_overview_excerpt(source)
            if excerpt is not None:
                index, quote = excerpt
                typed = dict(kind="grounded", locale=locale, text=f"«{quote}» [1]",
                             citations=[dict(rows[index], quote=quote)])
                safe = _verified_local(typed, rows, source=source, scope_end=scope_end)
                if safe:
                    # Literal rescue is useful partial evidence, not a
                    # verified field/compound completeness assertion.
                    coverage = replace(coverage, covered=(), missing=request.fields)
        if not safe:
            return LocalAssessment("not_found", document, requested=request.fields,
                                   covered=(), missing=request.fields)
    elif not safe and not request.fields:
        typed = extract_answer(local_body, rows)
        safe = _verified_local(typed, rows)

    eligible = bool((required or explicit_overview) and request.fields and "other" not in request.fields
                    and selected["is_syllabus"] and source.coverage == "manifest_verified" and not body.local_only)
    if eligible:
        return LocalAssessment("partial" if safe else "not_found", document, source.fingerprint,
                               True, request.fields, coverage.covered, coverage.missing,
                               typed if safe else None, rows if safe else (), overview_scoped=is_overview)
    if request.fields and selected["is_syllabus"] and source.coverage != "manifest_verified" and not body.local_only:
        return LocalAssessment("legacy_source", document, requested=request.fields, covered=coverage.covered,
                               missing=coverage.missing, result=typed if safe else None, rows=rows if safe else ())
    return LocalAssessment("partial" if safe else "not_found", document,
                           requested=request.fields, covered=coverage.covered, missing=coverage.missing,
                           result=typed if safe else None, rows=rows if safe else (), overview_scoped=is_overview)
