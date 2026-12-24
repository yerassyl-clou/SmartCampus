"""Positive, exact selected-course front matter and assessment-table extraction.

The caller owns authentication, selection and manifest assembly. This module
never supplies external eligibility, rewrites a document, or calls a model.
A later foreign appendix cannot erase a previously proved root-local quote;
it also cannot contribute facts to the root. Unknown headings never reopen
scope. Only explicit observed identity + original course-level headings or
coherent assessment rows are used. Outputs remain partial.
"""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import re
from unicodedata import normalize

from .context import FullSyllabusContext
from .local_focus import (_rows, _safe_ref, _code_header, _COURSE_CODE_LABEL, _APPENDIX,
                          _SUBORDINATE_HEAD, _FOCUSED_HEADING_FORMAT, _LOCAL_OVERVIEW_TITLE,
                          _LOCAL_OVERVIEW_OTHER_SYLLABUS, _LOCAL_OVERVIEW_ALTERNATE_COURSE, _focused_stale_section)
from .validate import Citation, ValidatedAnswer, known_prompt_directive, local_course_overview_scope_quote_safe
from ..grading import (CATEGORY, TOTAL, NUMBER, WEIGHT, category, _legacy_complete_candidates,
                       _grade_signature, _grade_label, _NONCURRENT_GRADE_CONTEXT)
from ..syllabus_evidence import Passage, Fact, passages, lines

_TITLE = re.compile(r"^(?:course (?:name|title)|(?:name|title) of (?:the )?(?:course|discipline|subject)|"
                    r"discipline(?: name| title)?|subject(?: name| title)?|"
                    r"название (?:курса|дисциплины|предмета)|наименование дисциплины|пәннің атауы)"
                    r"\s*(?:(?:[:|–—-])\s*(?P<title>[^\r\n]+))?\s*$", re.I)
_DESCRIPTION = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?"
    r"(?:course (?:description|overview|objectives?|aims?|purpose)|(?:brief|short|general) (?:course|discipline|subject) (?:description|overview)|"
    r"(?:brief |short )?(?:description|purpose|aim|objectives?) of (?:the )?(?:course|discipline|subject)|"
    r"(?:discipline|subject) (?:description|overview|objectives?|aims?)|"
    r"(?:краткое )?описание (?:дисциплины|курса|предмета)|цел[ьи] (?:дисциплины|курса)|пәннің (?:сипаттамасы|мақсаты))"
    r"\s*(?:(?:[:|–—-])\s*(?P<body>.*))?$", re.I)
_BODY = re.compile(r"^(?:(?:the|this) (?:course|discipline|subject)\s+(?:aims?|introduces|covers|provides|explores|focuses on|is (?:designed|aimed|intended))\b|"
    r"(?:the )?(?:aim|purpose|objective) of (?:the )?(?:course|discipline|subject) is\b|"
    r"students? (?:will|learn|should|can|are expected to)\b|by the end of (?:this|the) course\b|"
    r"(?:to\s+)?(?:learn|build|develop|understand|apply|design|create|study|explore|analy[sz]e|compare|evaluate|"
    r"introduce|acquire|demonstrate|practice|practise|investigate|interpret|identify|explain)\b|"
    r"(?:курс|дисциплина)\s+(?:направлен\w*|предназначен\w*|знакомит|охватывает)|"
    r"(?:изучить|освоить|развить|научиться|сформировать)|(?:бұл|осы) пән\b)",re.I)
_DIRECT_COURSE_SUBJECT = re.compile(r"^(?:(?:the|this) (?:course|discipline|subject)\s+(?P<body>.+)|"
                                    r"(?:the )?(?:aim|purpose|objective) of (?:this|the) (?:course|discipline|subject) is\s+(?P<aim>.+))$",re.I)
_COURSE_GRADE_DECLARATION = re.compile(r"^(?:the )?(?:final|overall) course grade\b[^\r\n]{0,160}\b(?:assessment components?|grading|weights)\b[^\r\n]{0,100}\b(?:following|next) table\b",re.I)
_UNTITLED_SYLLABUS = re.compile(r"^(?:syllabus|course syllabus|силлабус|пән силлабусы)\s*[:.]?$",re.I)
_UNTITLED_GRADE = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?(?:course (?:assessment|grading|evaluation)|"
                            r"(?:assessment|grading) (?:breakdown|weights)|распределение баллов|бағалау салмақтары)\s*[:.]?$",re.I)
_EARLY_METADATA = re.compile(r"^(?:instructor|lecturer|contact|teacher|преподаватель|оқытушы)\b",re.I)
_NAMED = re.compile(r'["“«]([^"”»\r\n]+)["”»]\s+(?:course|subject|discipline)\s+(?:aims? to|is designed to|introduces|covers|focuses on)\s+[^\r\n]+',re.I)
_TABLE = re.compile(r"^table:(\d+),row:(\d+)$")
_PARAGRAPH = re.compile(r"^paragraph:(\d+)$")
_LABEL_HEAD = re.compile(r"^(?:(?:course )?(?:assessment|grading|evaluation)(?: component| components| criteria| criterion| type| item| items| activity| activities)?|"
                         r"component|components|activity|activities|type of (?:assessment|work)|criteria|assessment methods?)$",re.I)
_PERCENT_HEAD = re.compile(r"^(?:%|percentage|percent|(?:grade |assessment )?weight(?:s)?\s*[,(:]?\s*%\s*\)?|share\s*\(\s*%\s*\))$",re.I)
_BARE_WEIGHT_HEAD = re.compile(r"^(?:weight|weights)$",re.I)
_STRONG_COMPONENT_HEAD = re.compile(r"^(?:course )?(?:assessment components?|assessment methods?|type of assessment|evaluation criteria)$",re.I)
_POINTS_HEAD = re.compile(r"^(?:points?|marks?|max(?:imum)?\s+(?:(?:number of|score in)\s+)?(?:points?|marks?))$",re.I)
_SUBORDINATE_CONTEXT = re.compile(
    r"^(?:week|section|chapter|unit|module|lab(?:oratory)?|lesson|assignment|prerequisite|недел\w*|раздел\w*|модул\w*|апта)\b"
    r".{0,100}\b(?:example|sample|supplemental|obsolete|foreign|prerequisite|reference|other course|another course|пример|образец|пререквизит\w*|үлгі)\b",re.I)
_SUBORDINATE_GRADE = re.compile(
    r"^(?:(?:final|term|coursework)\s+)?(?:project|assignment|lab(?:oratory)?|exercise|practicum|tutorial|lesson|module|homework)"
    r"\s+(?:assessment|grading|evaluation|rubric|scoring|marks)\b",re.I)
_ASSESSMENT_FOR = re.compile(r"^(?:the|this) (?:next |following )?(?:assessment|grading|evaluation) table "
                             r"(?:is for|applies to) (?P<name>[^.!?]{2,120})[.!?]?$",re.I)
_STRUCTURAL_TAIL = re.compile(r"(?:[.!?;]\s+|\|\s*)(?=\S)")
_OVERVIEW_SUBSECTION = re.compile(r"^(?:week|section|chapter|unit|module|lab(?:oratory)?|lesson|assignment|(?:course )?prerequisites?|недел\w*|раздел\w*|модул\w*|апта)\b",re.I)
_GRADE_ROW_BAD = re.compile(r"\b(?:penalt\w*|minimum|threshold|bonus|late|missed|at least|pass|fail|example|sample|obsolete|old)\b",re.I)
_SCOPE_STOP = re.compile(r"^(?:prerequisite|co-requisite|course schedule|calendar|weekly plan|assessment|grading|evaluation|"
                         r"learning outcomes|attendance policy|references|literature|contact|instructor)\b",re.I)


def _key(value):
    return " ".join(_FOCUSED_HEADING_FORMAT.sub("", normalize("NFKC",value)).casefold().strip(' \t"«»“”').split())


def _same(a,b):
    return bool(a and b and _key(a)==_key(b))


def _different_assessment_target(value,name):
    marker=_ASSESSMENT_FOR.fullmatch(value.strip())
    if marker is None:return False
    target=marker["name"].strip()
    return not (name and (_same(target,name) or _key(target) in ("this course","the course","the current course")))


def _embedded_structure(value,name):
    """Reject structural second title/code masked inside a stored paragraph.

    Do not search ordinary course-code mentions within prose. Only an
    unmistakable labelled metadata tail or identifier immediately following
    a sentence/semicolon or cell delimiter is a scope boundary. A single
    explicit label/value metadata pair is its own allowed role.
    """
    for raw in normalize("NFKC",value).splitlines():
        for split in _STRUCTURAL_TAIL.finditer(raw):
            tail=raw[split.end():].strip(); left=raw[:split.start()].strip()
            if (_TITLE.fullmatch(tail) or _LOCAL_OVERVIEW_TITLE.fullmatch(tail)
                    or _COURSE_CODE_LABEL.fullmatch(tail) or _different_assessment_target(tail,name)):
                return True
            if _code_header(_key(tail)):
                plain_pair=(split.group().startswith("|") and "|" not in tail and
                         (_TITLE.fullmatch(left) or _LOCAL_OVERVIEW_TITLE.fullmatch(left) or _COURSE_CODE_LABEL.fullmatch(left)))
                # A typed calendar metadata value is not a course code.
                calendar_pair=(split.group().startswith("|") and re.fullmatch(r"(?:semester|term|academic year|year)",left,re.I)
                               and re.fullmatch(r"(?:fall|autumn|spring|summer|winter) 20\d{2}",tail,re.I))
                if not plain_pair and not calendar_pair:return True
    return False


def _refs_before(source, block, end, by_id=None):
    if by_id is None:by_id={str(span.chunk_id):(idx,span) for idx,span in enumerate(source.spans)}
    return bool(block.refs and all(_safe_ref(source,ref,by_id,end) is not None for ref in block.refs))


def _inside_root(source,block,scope,by_id):
    """Physical root boundary only for unquoted material traversed to a table.

    Every emitted literal still passes _safe_ref/quote safety. A harmless
    unrelated sentence that itself is not displayable cannot truncate a
    later current course table; foreign scope already stops _current_root.
    """
    for ref in block.refs:
        item=by_id.get(ref["chunk_id"])
        if item is None:return False
        _,span=item
        if (ref["document_id"]!=str(source.document_id) or ref["page_or_section"]!=span.locator
                or ref["quote"]!=span.excerpt or span.end>scope):return False
    return bool(block.refs)


@dataclass(frozen=True)
class _Root:
    name: str | None
    anchor: Passage | None
    index: int
    scope: int
    blocks: tuple[Passage,...]


def _current_root(source,course_title,*,allow_untitled=False):
    if (type(source) is not FullSyllabusContext or source.coverage!="manifest_verified"
            or known_prompt_directive(source.full_text) or known_prompt_directive(normalize("NFKC",source.full_text))):
        return None
    blocks=tuple(passages(_rows(source))); by_id={str(s.chunk_id):s for s in source.spans}
    name=None; anchor=None; anchor_index=-1; pending_title=None; known_code=None; pending_code=False
    content=False; explicit_course_content=False; previous=""; scope=len(source.full_text); early_bare={}
    table_starts={}; table_rows=set()
    for i,block in enumerate(blocks):
        # Stored block rows are used only for matching. Native per-cell refs
        # remain separate and every displayed quote must map to one span.
        start=min(by_id[r["chunk_id"]].start for r in block.refs)
        if table:=_TABLE.fullmatch(block.locator):
            identity=(int(table[1]),int(table[2]))
            table_starts.setdefault(identity[0],start)
            locations=[r["page_or_section"] for r in block.refs]
            # The actual stored DOCX row may be one complete native row,
            # or the legacy ordered individual cells. Repeated/gapped or
            # mixed row/cell ordinals do not prove a coherent table.
            shape=(locations==[block.locator] or locations==[
                f"{block.locator},cell:{j}" for j in range(1,len(locations)+1)])
            if not shape or identity in table_rows:
                scope=min(scope,table_starts[identity[0]]);break
            table_rows.add(identity)
        row=" ".join(block.text.split())
        if _embedded_structure(block.text,name):
            scope=min(scope,start);break
        block_stop=False
        # Explicit current-course identity is positive evidence. After it
        # a different name/code or subordinate appendix never reopens scope.
        title=(_TITLE.fullmatch(row) or _LOCAL_OVERVIEW_TITLE.fullmatch(row)) if "\n" not in block.text else None
        if pending_title is not None:
            candidate=row
            if title or not 2<=len(candidate)<=120 or "|" in candidate or ";" in candidate or not local_course_overview_scope_quote_safe(candidate):
                return None
            label=pending_title;pending_title=None
            if name and not _same(candidate,name):
                return None if name is None else _Root(name,anchor,anchor_index,min(scope,start),blocks)
            if name is None:
                name=candidate; anchor=Passage(label.text+"\n"+block.text,label.refs+block.refs);anchor_index=i
            previous="";continue
        if title:
            if name is None and explicit_course_content:
                # A first formal title after earlier explicitly scoped course
                # prose is not proof that later material belongs to it.
                scope=min(scope,start);break
            candidate=(title["title"] or "").strip()
            if not candidate:
                if i>40 and not name: return None
                pending_title=block; previous="";continue
            if not 2<=len(candidate)<=120 or "|" in candidate or ";" in candidate or not local_course_overview_scope_quote_safe(candidate):return None
            if name and not _same(candidate,name):
                return None if name is None else _Root(name,anchor,anchor_index,min(scope,start),blocks)
            if name is None:
                if i>40:return None
                name=candidate;anchor=block;anchor_index=i
            if code:=_code_header(_key(candidate)):
                known_code=code[0]
            previous="";continue
        # Some genuine syllabi use a standalone title followed by a named
        # course description rather than a labelled title cell. Require
        # exact repeated identity, never infer it from the user's folder name.
        if named:=_NAMED.fullmatch(block.text.strip()):
            candidate=named[1].strip()
            if name and not _same(candidate,name):
                scope=min(scope,start);break
            if name is None:
                prior=early_bare.get(_key(candidate))
                if prior is not None and not explicit_course_content:
                    name=candidate;anchor_index,anchor=prior
                else:
                    # Do not silently turn an unmatched named course into a
                    # titleless selected-source anchor.
                    scope=min(scope,start);break
        if name is None and i<=40 and 2<=len(row)<=100 and "\n" not in block.text and "|" not in row and "@" not in row and not re.search(r"[.!?]$",row):
            early_bare.setdefault(_key(row),(i,block))
        for raw in block.text.splitlines():
            line=_key(raw)
            if not line:continue
            if (_APPENDIX.match(line) or _SUBORDINATE_HEAD.fullmatch(line) or _SUBORDINATE_CONTEXT.match(line) or _SUBORDINATE_GRADE.match(line)
                    or _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(line)
                    or previous and _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(previous+" "+line)
                    or _LOCAL_OVERVIEW_ALTERNATE_COURSE.search(line)
                    or _different_assessment_target(raw,name) or _focused_stale_section(raw)):
                block_stop=True;break
            if label:=_COURSE_CODE_LABEL.fullmatch(line):
                value=(label["value"] or "").strip()
                code=_code_header(value) if value else None
                if code and (known_code and code[0]!=known_code or content and not known_code):
                    block_stop=True;break
                if code:known_code=code[0]
                pending_code=not value
                previous=line;continue
            code=_code_header(line)
            if not code and previous and re.fullmatch(r"[a-z]{2,10}",previous) and re.match(r"^\d{2,4}",line):
                code=_code_header(previous+" "+line)
            # Assessment row numeric labels are not course codes; no arbitrary
            # relaxation of an unknown plain MATH/CS identifier.
            if code and _TABLE.fullmatch(block.locator) and (pair:=WEIGHT.fullmatch(row)) and CATEGORY.search(pair[1]):
                code=None
            if code:
                same_name=bool(code[1] and _same(code[1],name or course_title))
                if (known_code and code[0]!=known_code
                    or not known_code and not pending_code and not same_name):
                    block_stop=True;break
                known_code=code[0]
            pending_code=False
            if _DESCRIPTION.match(raw.strip()) or _direct_course_prose(raw.strip()):
                explicit_course_content=True;content=True
            elif _SCOPE_STOP.match(line):content=True
            previous=line
        if block_stop:
            scope=min(scope,start)
            break
    if pending_title is not None:return None
    if name is None:
        # This result is a bounded local source prefix only. A caller may
        # display independently positive course-level literal passages or
        # typed assessment evidence, but it is NEVER a named identity or
        # external eligibility proof.
        return _Root(None,None,-1,scope,blocks) if allow_untitled and scope>0 else None
    if anchor is None or not _refs_before(source,anchor,scope):return None
    return _Root(name,anchor,anchor_index,scope,blocks)


def positive_root_title(source,course_title=""):
    """Prove an actual observed formal title over the whole selected source.

    A prefix-local result cannot grant this whole-source identity. This is
    not an external routing authorization; caller still owns all privacy,
    content and native consent/budget guards.
    """
    root=_current_root(source,course_title)
    return root.name if root is not None and root.scope==len(source.full_text) else None


def _direct_course_prose(value):
    # A genuine declarative course subject is positive literal scope, not
    # a finite list of verbs. Keep the entire short original paragraph;
    # no paraphrase, foreign qualifier, prompt instruction or invented fact.
    m=_DIRECT_COURSE_SUBJECT.fullmatch(value.strip())
    return (bool(m) and 24<=len(value)<=800 and value.rstrip().endswith(".")
            and len(re.findall(r"[^\W\d_]+",m["body"] or m["aim"]))>=5
            and "|" not in value and local_course_overview_scope_quote_safe(value))


def _plain_body(value):
    value=value.strip()
    return (24<=len(value)<=800 and bool(_BODY.match(value) or _direct_course_prose(value)) and bool(re.search(r"[.!?]$",value))
            and "|" not in value and not _DESCRIPTION.fullmatch(value)
            and local_course_overview_scope_quote_safe(value))


def _emit(source,locale,heading,rows,scope):
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    used={}; out=[]
    for text,refs in rows:
        trial=dict(used); ordinals=[]
        for ref in refs:
            interval=_safe_ref(source,ref,by_id,scope)
            if interval is None:break
            i,start,end=interval
            if i in trial:
                ordinal,a,b=trial[i]
                if not (a<=start<=end<=b or start<=a<=b<=end):break
                start,end=min(a,start),max(b,end)
            else:ordinal=len(trial)+1
            quote=source.spans[i].excerpt[start:end]
            if len(quote)>800 or not local_course_overview_scope_quote_safe(quote) or source.spans[i].excerpt.count(quote)!=1:break
            trial[i]=(ordinal,start,end)
            if ordinal not in ordinals:ordinals.append(ordinal)
        else:
            if not ordinals or len(trial)>32:return None
            used=trial;out.append(text+" "+"".join(f"[{v}]" for v in ordinals));continue
        return None
    if not out:return None
    cites=tuple(Citation(source.spans[i].chunk_id,source.spans[i].locator,start,end,
                  sha256((source.spans[i].locator+"\0"+source.spans[i].excerpt[start:end]).encode()).hexdigest())
                for i,(_,start,end) in used.items())
    return ValidatedAnswer("partial","grounded",heading+"\n"+"\n".join(out),cites)


def local_root_overview_answer(source,locale,course_title):
    """Explicit early current-course heading + exact original prose only."""
    if locale not in ("en","ru","kk"):return None
    root=_current_root(source,course_title,allow_untitled=True)
    if root is None:return None
    candidates=[]; direct=[]; by_id={str(span.chunk_id):(idx,span) for idx,span in enumerate(source.spans)}
    for i,block in enumerate(root.blocks[root.index+1: min(len(root.blocks),root.index+32)],root.index+1):
        if not _refs_before(source,block,root.scope,by_id):break
        # A numbered course heading and its immediate body may be merged
        # inside one stored paragraph/page, or consecutive Word paragraphs.
        if (_SCOPE_STOP.match(_key(block.text)) or _OVERVIEW_SUBSECTION.match(_key(block.text))) and not _DESCRIPTION.match(block.text.strip()):
            # Ordinary leading metadata is not a sibling course, and is not
            # included in the answer. Never step over a substantive section.
            if root.name is None and not candidates and _EARLY_METADATA.match(_key(block.text)):continue
            break
        raw=block.text.strip(); pieces=raw.splitlines()
        hit=_DESCRIPTION.fullmatch(pieces[0]) if pieces else None
        if hit is None:
            # Explicit named current course prose, not an arbitrary later
            # subject. The independently observed title is the scope pin.
            named=_NAMED.fullmatch(raw)
            if root.name and named and _same(named[1],root.name) and 30<=len(raw)<=800 and raw.endswith((".","!","?")) and local_course_overview_scope_quote_safe(raw):
                candidates.append((raw,block.refs));continue
            if root.name is None and _direct_course_prose(raw):
                direct.append((raw,block.refs))
            continue
        body=(hit["body"] or "").strip()
        if len(pieces)>1:
            body="\n".join(([body] if body else [])+pieces[1:]).strip()
        if body:
            if _plain_body(body):candidates.append((body,block.refs))
        elif i+1<len(root.blocks):
            following=root.blocks[i+1]
            a,b=_PARAGRAPH.fullmatch(block.locator),_PARAGRAPH.fullmatch(following.locator)
            if (a and b and int(b[1])==int(a[1])+1 and _refs_before(source,following,root.scope,by_id)
                    and _plain_body(following.text)):
                candidates.append((following.text.strip(),block.refs+following.refs))
        # Root has a positive course description. Keep scanning until the
        # next top-level context to reject contradictory duplicate headings.
    if candidates:
        if len({text for text,_ in candidates})!=1:return None
        excerpts=candidates[:1]
    else:
        # Independent ordinary course-prose paragraphs can legitimately
        # describe different aspects. Quote at most two in original order,
        # rather than treating different literal sentences as conflicting
        # duplicate formal headings. No merged/artificial claim.
        excerpts=[]; seen=set()
        for text,refs in direct:
            if text not in seen:excerpts.append((text,refs));seen.add(text)
            if len(excerpts)==2:break
        if not excerpts:return None
    heading={"en":"Confirmed description from the selected course document:","ru":"Подтверждённое описание из выбранного документа курса:",
             "kk":"Таңдалған пән құжатындағы расталған сипаттама:"}[locale]
    title_label={"en":"Course named in the document","ru":"Название курса в документе","kk":"Құжаттағы пән атауы"}[locale]
    rows=[("«"+text+"»",refs) for text,refs in excerpts]
    if root.name is not None:rows.insert(0,(title_label+": «"+root.name+"»",root.anchor.refs))
    return _emit(source,locale,heading,rows,root.scope)


def _safe_component_label(label,strong):
    # A genuinely declared assessment-component column establishes the
    # role of arbitrary course-specific labels. Keep exact source text;
    # never infer a category or treat any generic numerical table as grades.
    return (2<=len(label)<=105 and any(ch.isalpha() for ch in label)
            and not _GRADE_ROW_BAD.search(label) and local_course_overview_scope_quote_safe(label)
            and (strong or bool(CATEGORY.search(label))))


def _explicit_table(group):
    header=group[0]; cells=[v.strip() for v in header.text.split("|")]
    if not 2<=len(cells)<=3 or not _LABEL_HEAD.fullmatch(cells[0]):return []
    strong=bool(_STRONG_COMPONENT_HEAD.fullmatch(cells[0]))
    bare=len(cells)==2 and bool(_BARE_WEIGHT_HEAD.fullmatch(cells[1]))
    choices=[(i,"%" if _PERCENT_HEAD.fullmatch(v) else "points") for i,v in enumerate(cells[1:],1)
             if _PERCENT_HEAD.fullmatch(v) or _POINTS_HEAD.fullmatch(v)]
    if bare:
        # A bare Weight heading alone does not specify units. Every actual
        # component row and any total must state the same unit explicitly.
        explicit=[]
        for row in group[1:]:
            parts=[v.strip() for v in row.text.split("|")]
            if len(parts)!=2:return []
            unit_match=re.fullmatch("("+NUMBER+r")\s*(%|points?|marks?)",parts[1],re.I)
            if unit_match is None:return []
            explicit.append("%" if unit_match[2]=="%" else "points")
        if not explicit or len(set(explicit))!=1:return []
        choices=[(1,explicit[0])]
    if len(choices)!=len(cells)-1 or len({unit for _,unit in choices})!=len(choices):return []
    idx,unit=next(((i,u) for i,u in choices if u=="%"),choices[0])
    facts=[]; names=set(); total=Decimal(0); explicit_total=None
    for row in group[1:]:
        parts=[v.strip() for v in row.text.split("|")]
        if len(parts)!=len(cells):return []
        label=parts[0]
        numbers=[]
        for j,u in choices:
            suffix=r"\s*%?" if u=="%" else r"(?:\s+(?:points?|marks?))?"
            m=re.fullmatch("("+NUMBER+")"+suffix,parts[j],re.I)
            if not m:return []
            numbers.append((j,m[1]))
        value=dict(numbers)[idx]; n=Decimal(value.replace(",","."))
        if TOTAL.fullmatch(label):
            if explicit_total is not None or row is not group[-1]:return []
            explicit_total=n; continue
        key=_grade_label(label)
        if (key in names or not _safe_component_label(label,strong) or not n>0
                or unit=="%" and n>=100):return []
        names.add(key);total+=n;facts.append(Fact(f"{label} — {value}{'%' if unit=='%' else ' points'}",(header,row)))
    if len(facts)<2 or explicit_total is not None and explicit_total!=total:return []
    # An exact unit-bearing table with missing total may still establish
    # individually published values; never infer the omitted assessment.
    if unit=="%" and (total>100 or explicit_total is not None and total!=100):return []
    if explicit_total is not None:
        facts[-1]=Fact(facts[-1].text, facts[-1].evidence+(group[-1],))
    return facts


def local_table_grade_answer(source,locale,course_title=None):
    """Coherent current assessment table, no guessed points-to-% conversion.

    Exact selected-document identity and root scope stop on foreign material.
    Prefer existing verified table grammar and additionally accept exact
    explicit header units in two/three-column DOCX tables. Conflicting
    complete tables deny rather than selecting a convenient one.
    """
    if locale not in ("en","ru","kk"):return None
    root=_current_root(source,course_title,allow_untitled=True)
    if root is None:return None
    groups=[]; current=[]; previous=None
    by_id={str(span.chunk_id):(idx,span) for idx,span in enumerate(source.spans)}
    # For a titleless selected document require independent course-level
    # provenance BEFORE the grade table, not merely a numeric rubric.
    untitled_course_end=None; grade_markers=[]
    if root.name is None:
        overview=local_root_overview_answer(source,locale,course_title)
        if overview:
            span_by_uuid={span.chunk_id:span for span in source.spans}
            untitled_course_end=max(span_by_uuid[c.chunk_id].start+c.quote_end for c in overview.citations)
        for i,block in enumerate(root.blocks):
            if not _inside_root(source,block,root.scope,by_id):break
            if not _refs_before(source,block,root.scope,by_id):continue
            end=max(by_id[r["chunk_id"]][1].end for r in block.refs)
            if i<12 and _UNTITLED_SYLLABUS.fullmatch(block.text.strip()):
                untitled_course_end=min(untitled_course_end or end,end)
            if (_UNTITLED_GRADE.fullmatch(block.text.strip()) or _COURSE_GRADE_DECLARATION.match(block.text.strip())):
                grade_markers.append(end)
    for block in root.blocks[root.index+1:]:
        if not _inside_root(source,block,root.scope,by_id):break
        m=_TABLE.fullmatch(block.locator)
        key=(int(m[1]),int(m[2])) if m else None
        if current and (key is None or key!=(previous[0],previous[1]+1)):
            groups.append(current);current=[]
        if key is not None:current.append(block)
        previous=key
    if current:groups.append(current)
    candidates={}
    for group in groups:
        cells=[v.strip() for v in group[0].text.split("|")]
        declared=(len(cells)>=2 and bool(_LABEL_HEAD.fullmatch(cells[0])) and
                  any(_PERCENT_HEAD.fullmatch(v) or _POINTS_HEAD.fullmatch(v) or _BARE_WEIGHT_HEAD.fullmatch(v) for v in cells[1:]))
        if root.name is None:
            start=min(by_id[r["chunk_id"]][1].start for r in group[0].refs)
            preceding_grade=any(end<=start for end in grade_markers)
            course_proof=untitled_course_end is not None and untitled_course_end<=start
            # Explicit typed assessment table or a coherent existing grade
            # table in an independently labelled course-grade section.
            if not (preceding_grade or course_proof and (declared or bool(_LABEL_HEAD.fullmatch(cells[0])))):
                if declared:return None
                continue
        if len(group)<2 or len(group)>16 or any(_NONCURRENT_GRADE_CONTEXT.search(row.text) for row in group):
            if declared:return None
            continue
        # A second declared current table is real competing evidence even if
        # incomplete/malformed. Do not silently pick the convenient complete
        # one. Unrelated resources/other tables do not have this declaration.
        if declared:
            exact=_explicit_table(group)
            if not exact:return None
            versions=[exact]
        else:
            # Existing parser operates on one physically contiguous table.
            versions=list(_legacy_complete_candidates(list(lines(group)),False))
        for facts in versions:
            if not facts or len(facts)<2:continue
            signature=_grade_signature(facts)
            if signature is None or any(not _safe_component_label(f.text.rpartition(" — ")[0],
                    declared and bool(_STRONG_COMPONENT_HEAD.fullmatch(cells[0]))) for f in facts):continue
            if len({v[0] for v in signature})!=len(signature):continue
            candidates.setdefault(signature,facts)
    if len(candidates)!=1:return None
    facts=next(iter(candidates.values())); output=[]
    for i,fact in enumerate(facts):
        label,_,value=fact.text.rpartition(" — ")
        refs=tuple(r for evidence in fact.evidence for r in evidence.refs)
        if i==0 and root.anchor is not None:refs=root.anchor.refs+refs
        output.append((f"{category(label,locale=='ru')} — {value}",refs))
    heading={"en":"Confirmed values from an assessment table in the selected document (may be incomplete):",
             "ru":"Подтверждённые значения из таблицы оценивания в выбранном документе (возможно, не все компоненты):",
             "kk":"Таңдалған құжаттағы бағалау кестесінің расталған мәндері (толық болмауы мүмкін):"}[locale]
    title_label={"en":"Course named in the document","ru":"Название курса в документе","kk":"Құжаттағы пән атауы"}[locale]
    if root.name is not None:output.insert(0,(title_label+": «"+root.name+"»",root.anchor.refs))
    return _emit(source,locale,heading,output,root.scope)
