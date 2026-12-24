"""Verified local evidence for independent natural clause fields.

Reuses exact P0 R2 local_focus and P1 R2 closed outline proof, not lexical
scoring. No external routing or writer. Each block retains exact citations
and its own localized caveats; unsafe/missing fields never contaminate
another independently proved field.
"""
from hashlib import sha256
import re
from unicodedata import normalize

from .auto_compose import local_outline_proof
from .validate import (
    Citation, ValidatedAnswer, _safe_quote_for_text, known_prompt_directive,
    _focused_stale_section, _LOCAL_OVERVIEW_OTHER_SYLLABUS, _LOCAL_OVERVIEW_TITLE,
    local_course_overview_scope_quote_safe,
)

_FOCUS = {
 "en":{"overview":"what is this course about","topics":"what topics are covered in this course",
       "attendance":"what are the attendance rules and are there points for attendance","midterm":"which week is the midterm"},
 "ru":{"overview":"что проходит этот предмет","topics":"какие темы изучает предмет",
       "attendance":"какие правила посещения и есть ли за это баллы","midterm":"на какой неделе будет мидтерм"},
 "kk":{"overview":"осы пән туралы қысқаша айтып бер","topics":"осы пәнде қандай тақырыптар оқытылады",
       "attendance":"қатысу ережелері қандай және ол үшін балл бар ма","midterm":"мидтерм қай аптада болады"},
}
_LABEL={
 "en":{"overview":"Confirmed course objective excerpt:","grading":"Confirmed assessment excerpts:","deadlines":"Confirmed submission cutoff (not an exhaustive schedule):",
       "week":"Confirmed topic for requested week:","missing":"Other requested details could not be verified from this selected source."},
 "ru":{"overview":"Подтверждённая выдержка о цели курса:","grading":"Подтверждённые выдержки об оценивании:","deadlines":"Подтверждённый срок сдачи (не полный календарь):",
       "week":"Подтверждённая тема запрошенной недели:","missing":"Остальные запрошенные сведения не удалось подтвердить по выбранному источнику."},
 "kk":{"overview":"Пәннің мақсаты туралы расталған үзінді:","grading":"Бағалау туралы расталған үзінділер:","deadlines":"Расталған тапсыру мерзімі (толық күнтізбе емес):",
       "week":"Сұралған аптаның расталған тақырыбы:","missing":"Қалған сұралған мәліметтер таңдалған дереккөзден расталмады."},
}
_BARE_COURSE_HEADING=re.compile(r"^(?P<code>[A-Z]{2,8})\s*\d{2,5}[A-Z]?\s*(?:[:|—–-]\s*|\s+)[^\n]{2,120}$")
_STRUCTURAL_CODE={"WEEK","UNIT","TOPIC","MODULE","LAB","PART","CHAPTER","SECTION","PAGE","TABLE",
                  "LESSON","LECTURE","EXAM","ECTS","COURSE","SESSION"}
_SUBORDINATE=re.compile(
    r"^(?:appendix|annex|supplement|example|sample|illustration|reference schedule|prior semester|previous semester|"
    r"previous term|draft schedule|old schedule|пример|приложение|образец|предыдущий семестр|қосымша|үлгі)\b|"
    r"^(?:week|unit|module|section|chapter|lab|недел\w*|модул\w*|раздел\w*|апта)\b.{0,80}"
    r"\b(?:example|sample|supplemental|obsolete|foreign|prerequisite|reference|пример|образец|пререквизит\w*|үлгі)\b",re.I)



def source_conflict(source):
    """Explicit prompt/stale/other-syllabus or multiple title veto.

    A recognizable new bare course-code/title after an actual current
    title is not ordinary section evidence (Astra mixed-MATH 201 repro).
    This is a conservative negative, not positive whole-course authority.
    """
    if known_prompt_directive(source.full_text) or _focused_stale_section(source.full_text):
        return True
    title_seen=False; titles=set();previous="";nonempty=0
    for raw in source.full_text.splitlines():
        line=" ".join(normalize("NFKC",raw).split())
        if not line:
            continue
        nonempty+=1
        lower=line.casefold()
        if _SUBORDINATE.search(line):
            return True
        if _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(lower) or previous and _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(previous+" "+lower):
            return True
        previous=lower
        if title:=_LOCAL_OVERVIEW_TITLE.fullmatch(lower):
            if title["title"]:
                titles.add(title["title"].strip())
                title_seen=True
            if len(titles)>1:
                return True
        elif (title_seen or nonempty>1) and (heading:=_BARE_COURSE_HEADING.fullmatch(line)):
            if heading["code"] not in _STRUCTURAL_CODE:
                return True
    return False


def broad_identity_clear(source,course_title):
    """New broad-only conservative identity precheck.

    R3's root-scope scanner properly stops later foreign codes after formal
    course metadata. For an actual bare initial title, a following unlabeled
    course code is ambiguous: do not send the entire selected text merely
    because no formal root section has yet established identity. This does
    not alter R3 local proof, old closed intents, or explicit legacy AI.
    """
    from .local_focus import _code_header,_COURSE_CODE_LABEL,_TITLE_CELL,_FOCUSED_HEADING_FORMAT

    def root_key(text):
        return " ".join(_FOCUSED_HEADING_FORMAT.sub("",normalize("NFKC",text)).casefold().split())

    lines=[line for raw in source.full_text.splitlines() if (line:=root_key(raw))]
    active=root_key(course_title)
    names={active} if active else set()
    codes=set()
    if active_header:=_code_header(active):
        codes.add(active_header[0])
        if active_header[1]:
            names.add(active_header[1])
    bare_root=bool(lines and active and lines[0]==active)

    def same_current_name(name):
        header=_code_header(name)
        return name in names or bool(header and (header[0] in codes or header[1] and header[1] in names))

    previous=""; pending_label=None; pending_title=False
    for i,line in enumerate(lines):
        if pending_title:
            if bare_root and not same_current_name(line):
                return False
            names.add(line)
            if header:=_code_header(line):
                if codes and header[0] not in codes:
                    return False
                codes.add(header[0])
                if header[1]:
                    names.add(header[1])
            pending_title=False;pending_label=None;previous=line
            continue
        title=_LOCAL_OVERVIEW_TITLE.fullmatch(line)
        if title or _TITLE_CELL.fullmatch(line):
            name=title["title"] if title else ""
            if name:
                if bare_root and not same_current_name(name):
                    return False
                names.add(name)
                if header:=_code_header(name):
                    if codes and header[0] not in codes:
                        return False
                    codes.add(header[0])
                    if header[1]:
                        names.add(header[1])
            else:
                pending_title=True
            pending_label=None;previous=line
            continue
        if label:=(_COURSE_CODE_LABEL.fullmatch(line) or _COURSE_CODE_LABEL.fullmatch(line.rstrip(" :|—–-"))):
            value=label["value"] or ""
            if header:=_code_header(value):
                if codes and header[0] not in codes:
                    return False
                codes.add(header[0])
            pending_label=i if not value else None
            previous=line
            continue
        direct=_code_header(line)
        split=(_code_header(previous+" "+line) if not direct and previous and
               re.fullmatch(r"[a-z]{2,10}",previous) and re.match(r"^\d{2,4}",line) else None)
        header=direct or split; start=i if direct else i-1
        if header:
            code,name=header
            labelled=pending_label is not None and start==pending_label+1
            # Only first root header, known same code/title, or explicitly
            # labelled root metadata can establish this identifier.
            if codes and code not in codes:
                return False
            if not (start==0 or labelled or code in codes or name and name in names):
                return False
            codes.add(code)
            if name:
                names.add(name)
            pending_label=None
        elif not (pending_label==i-1 and re.fullmatch(r"[a-z]{2,10}",line)):
            pending_label=None
        previous=line
    return not pending_title


def _citation(span,start,end):
    quote=span.excerpt[start:end]
    return Citation(span.chunk_id,span.locator,start,end,sha256((span.locator+"\0"+quote).encode()).hexdigest())


def _outline_block(source,field,locale):
    # Only P1 positive closed-source proof may establish later grade/cutoff
    # fields. Unknown heading can prove at most its early adjacent objective.
    proof=local_outline_proof(source)
    if field!="overview" and not proof.external_scope:
        return None
    target={"overview":"objective","deadlines":"deadline"}.get(field,field)
    selected=[fact for fact in proof.facts if fact.field==target]
    if not selected:
        return None
    used={};count=0;out=[_LABEL[locale][field]]
    for fact in selected:
        span=source.spans[fact.span_index]
        start=span.excerpt.index(fact.line);end=start+len(fact.line)
        if fact.span_index not in used:
            count+=1;used[fact.span_index]=(count,start,end)
        else:
            ordinal,a,b=used[fact.span_index]
            used[fact.span_index]=(ordinal,min(a,start),max(b,end))
        out.append(f"«{fact.line}» [{used[fact.span_index][0]}]")
    citations=tuple(_citation(source.spans[i],start,end) for i,(_,start,end) in used.items())
    return ValidatedAnswer("partial","grounded","\n".join(out),citations)


def _week_block(source,field,locale):
    """Requested numeric week via the existing reviewed P0 schedule evidence
    primitives, not the generic first-three-topics rendering or a guess.
    One independent exact topic fact only; ambiguous duplicate topics deny.
    """
    from .local_focus import _current_scope,_rows,_safe_ref,_schedule_ref_clear
    from ..course_facts import week_topics
    from ..syllabus_evidence import passages
    scope=_current_scope(source)
    if scope is None:
        return None
    requested=int(field.split(":")[1])
    by_id={str(span.chunk_id):(i,span) for i,span in enumerate(source.spans)}
    facts=week_topics(list(passages(_rows(source))),requested)
    if len(facts)!=1:
        return None
    fact=facts[0]
    refs=[r for evidence in fact.evidence for r in evidence.refs]
    # Same actual week/table source proof as P0, with its schedule
    # cancellation/example-neighbor check applied to every requested row.
    if not refs or any(_safe_ref(source,r,by_id,scope) is None
                       or not _schedule_ref_clear(source,r,by_id) for r in refs):
        return None
    used={}
    for ref in refs:
        i,a,b=_safe_ref(source,ref,by_id,scope)
        if i in used:
            pa,pb=used[i];a,b=min(pa,a),max(pb,b)
        quote=source.spans[i].excerpt[a:b]
        if len(quote)>800 or not local_course_overview_scope_quote_safe(quote) or source.spans[i].excerpt.count(quote)!=1:
            return None
        used[i]=(a,b)
    citations=tuple(_citation(source.spans[i],a,b) for i,(a,b) in used.items())
    # week_topics' existing checked value is not a free-form new claim.
    if not citations or not _safe_quote_for_text(fact.text):
        return None
    text=_LABEL[locale]["week"]+f"\n{requested}: «{fact.text}» "+"".join(f"[{i+1}]" for i in range(len(citations)))
    return ValidatedAnswer("partial","grounded",text,citations)


def local_natural_answer(source,intent,locale):
    """Return (canonical local history shape, covered fields) or no evidence."""
    if source.coverage!="manifest_verified" or intent.blocked or source_conflict(source):
        return None,()
    from .local_focus import local_focused_answer
    by_id={span.chunk_id:span for span in source.spans}
    out=[];items=[];used={};covered=[]
    focused={}
    for field in intent.fields:
        if field in {"grading","deadlines"}:
            answer=_outline_block(source,field,locale)
        elif field.startswith("week:"):
            answer=_week_block(source,field,locale)
        elif field in _FOCUS[locale]:
            kind=field
            if kind not in focused:
                focused[kind]=local_focused_answer(source,question=_FOCUS[locale][kind],locale=locale)
            answer=focused[kind]
            if answer is None and field=="overview":
                answer=_outline_block(source,"overview",locale)
        else:
            continue
        if (type(answer) is not ValidatedAnswer or answer.status!="partial" or
                answer.kind!="grounded" or not answer.citations or
                not _safe_quote_for_text(re.sub(r"\[\d+\]","",answer.text))):
            continue
        # Existing history schema permits one exact quote per message/chunk.
        # Never join disjoint independent claims across unknown intervening
        # text. An already valid enclosing quote can cover the other claim;
        # otherwise omit that independent field, keeping the first safely.
        trial=[dict(row) for row in items]; allocated=dict(used); mapping={}
        for ordinal,cite in enumerate(answer.citations,1):
            span=by_id.get(cite.chunk_id)
            if (span is None or span.locator!=cite.locator or
                    not 0<=cite.quote_start<cite.quote_end<=len(span.excerpt) or
                    _citation(span,cite.quote_start,cite.quote_end).digest!=cite.digest):
                break
            quote=span.excerpt[cite.quote_start:cite.quote_end]
            if (not local_course_overview_scope_quote_safe(quote) or span.excerpt.count(quote)!=1):
                break
            row=dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
                     page_or_section=span.locator,quote=quote)
            if span.chunk_id in allocated:
                index=allocated[span.chunk_id]
                old=trial[index-1]["quote"]
                if quote not in old:
                    if old in quote:
                        trial[index-1]=row
                    else:
                        break
            else:
                index=len(trial)+1;allocated[span.chunk_id]=index;trial.append(row)
            mapping[ordinal]=index
        else:
            markers=[int(v) for v in re.findall(r"\[(\d+)\]",answer.text)]
            if not markers or set(markers)!=set(mapping) or len(trial)>32:
                continue
            text=re.sub(r"\[(\d+)\]",lambda m:f"[{mapping[int(m[1])]}]",answer.text)
            if sum(len(v) for v in out)+len(text)>9000:
                continue
            items,used=trial,allocated
            out.append(text);covered.append(field)
    if not out:
        return None,()
    if intent.unknown or len(covered)!=len(intent.fields):
        out.append(_LABEL[locale]["missing"])
    return dict(kind="grounded",locale=locale,text="\n\n".join(out),citations=items),tuple(covered)
