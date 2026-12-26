"""Local explicit native-paragraph grade rescue with positive root scope.

Uses the existing independently tested explicit grade parser, not a new
grade interpretation. Narrow current-course prefix grammar tolerates
recognized metadata and inert literal numeric records without treating
them as assessment scores. Unknown intervening course/module/title/prose
before the grade heading is not whole-course attribution proof.
"""
import re
from hashlib import sha256

from .validate import (Citation,ValidatedAnswer,local_course_overview_scope_quote_safe,
                       _LOCAL_OVERVIEW_TITLE,_LOCAL_COURSE_LEVEL_HEADING)
from .local_focus import _current_scope
from .local_natural_answer import source_conflict
from ..grading import (
    _PARAGRAPH_GRADE_HEADINGS,_grade_label,_paragraph_grade_weights,
    _explicit_non_table_weights,_grade_signature,grades,
)
from ..syllabus_evidence import passages,lines
from ..syllabus_answers import Plan,structured_assessment

# A named root title, not any arbitrary preceding text or a QA-specific
# title value. Synthetic prefix is merely a root label, not admission.
_ROOT=re.compile(r"^(?:(?:synthetic|fictional)\s+)?(?:course|subject|discipline|название курса|дисциплина|пәннің атауы)\s*[:—–-]\s*(?P<name>[^:;|\r\n]{2,120})$",re.I)
# Free-form front matter cannot prove that the later grading table belongs
# to this root. Recognize only bounded typed values; no embedded sentences,
# codes/titles, separators or arbitrary prose. Root course code is the one
# explicit exception for an identifier, and may occur at most once before
# the positively established objective.
_METADATA=re.compile(r"^(?P<label>course (?:code|credit(?:s)?|language|type)|credit(?:s)?|"
    r"academic (?:year|term)|semester|delivery|programme|program|department|"
    r"код курса|кредиты|семестр|язык обучения|пән коды|кредит саны)\s*[:—–-]\s*(?P<value>[^\r\n]{1,180})$",re.I)
_QA_NOTICE=re.compile(r"^(?:fictional material for (?P<name>[^\r\n]{2,60}) quality assurance\."
    r"|synthetic (?P<fixture>[^\r\n]{2,60}) quality-assurance fixture\. this is not a real class\.)$",re.I)
_LETTER_WORD=r"[^\W\d_]+"
_WORDS=re.compile(rf"^{_LETTER_WORD}(?:[ -]{_LETTER_WORD}){{0,15}}$")
# Reject structural/attribution terms in supposedly inert name or objective
# continuation, even without a delimiter. This new local-only proof is
# deliberately narrower than general course prose or full-syllabus AI.
_SCOPE_WORDS=re.compile(r"\b(?:course|subject|discipline|syllabus|assessment|grade(?:s|d)?|grading|"
    r"weights?|breakdown|scores?|points?|exam(?:s|ination)?|midterm|endterm|final|table|"
    r"appendix|annex|section|module|department|programme|program|belongs?|belonging|"
    r"following|below|above|other|another|different|previous|obsolete|foreign|prerequisite|"
    r"курс\w*|дисциплин\w*|силлабус\w*|оцен\w*|балл\w*|таблиц\w*|экзамен\w*|"
    r"раздел\w*|приложен\w*|друг\w*|принадлеж\w*|ниже|выше|"
    r"пән\w*|силлабус\w*|бағалау\w*|балл\w*|кесте\w*|емтихан\w*|бөлім\w*|"
    r"қосымша\w*|басқа|төменде|жоғарыда)\b",re.I)
_SYMBOLIC_CODE=re.compile(r"^[A-Za-z]{2,10} ?\d{2,5}[A-Za-z]?$")
_META_LABELS={
    "course code":"code","код курса":"code","пән коды":"code",
    "course credit":"credits","course credits":"credits","credit":"credits","credits":"credits",
    "кредиты":"credits","кредит саны":"credits",
    "course language":"language","язык обучения":"language",
    "course type":"type","academic year":"year","academic term":"term",
    "semester":"term","семестр":"term","delivery":"delivery","programme":"programme",
    "program":"programme","department":"department",
}


def _simple_name(value):
    return (2<=len(value)<=120 and len(value.split())<=8
            and _WORDS.fullmatch(value) is not None and not _SCOPE_WORDS.search(value))



# Real course titles can use an ordinary trailing number ("Game Design
# 2") or academic assessment vocabulary. Keep punctuation/embedded
# labels/internal code-title separators forbidden, not subject vocabulary.
_ROOT_NAME=re.compile(rf"^{_LETTER_WORD}(?:[ -]{_LETTER_WORD}){{0,7}}(?: [1-9]\d{{0,3}})?$")
_ATTRIBUTION_WORDS=re.compile(r"\b(?:course|subject|discipline|syllabus|appendix|annex|section|module|"
    r"department|programme|program|belongs?|belonging|following|below|above|another|previous|obsolete|foreign|"
    r"курс\w*|дисциплин\w*|силлабус\w*|раздел\w*|приложен\w*|принадлеж\w*|ниже|выше|"
    r"пән\w*|силлабус\w*|бөлім\w*|қосымша\w*|төменде|жоғарыда)\b",re.I)
_FOREIGN_WEIGHT_LINK=re.compile(
    r"\b(?:assessment weights?|grading weights?|grade breakdown|grading breakdown|assessment breakdown|"
    r"grading table|grade table|assessment table)\s+(?:of|for|from|belong\w*)\b",re.I)


def _root_name(value):
    return (2<=len(value)<=120 and _ROOT_NAME.fullmatch(value) is not None
            and not _ATTRIBUTION_WORDS.search(value))


def _typed_metadata(line):
    match=_METADATA.fullmatch(line)
    if not match:return None
    label=_META_LABELS[match["label"].casefold()]
    value=match["value"].strip()
    folded=value.casefold()
    if label=="code":ok=_SYMBOLIC_CODE.fullmatch(value)
    elif label=="credits":ok=re.fullmatch(r"[1-9]\d?(?:[.,][0-9])?(?: (?:ECTS|credits?))?",value,re.I)
    elif label=="language":ok=folded in {"english","russian","kazakh","английский","русский","казахский","қазақша","орысша","ағылшынша"}
    elif label=="type":ok=folded in {"mandatory","required","compulsory","elective","core","optional"}
    elif label=="year":ok=re.fullmatch(r"20\d{2}(?:[-/]20\d{2})?",value)
    elif label=="term":ok=re.fullmatch(r"(?:[1-9]\d?|fall|autumn|spring|summer|winter)(?: 20\d{2})?",value,re.I)
    elif label=="delivery":ok=folded in {"online","offline","hybrid","in person","on campus","blended"}
    else:ok=_simple_name(value)
    return label if ok else None
_OBJECTIVE=re.compile(r"^(?:course (?:objective(?:s)?|description|overview|purpose|aim(?:s)?|outcomes?)|"
    r"цели курса|описание курса|пәннің мақсаты|пәннің сипаттамасы)(?:\s*[:—–-]\s*(?P<body>[^\r\n]+))?$",re.I)
_OBJECTIVE_PROSE=re.compile(r"^(?:(?:this|the)(?: practice| synthetic| fictional)? course\s+"
    r"(?:teaches|introduces|covers|aims(?: to)?|is designed to|provides|helps|focuses on)\b"
    r"|(?:learn|build|compare|evaluate|analy[sz]e|develop|understand|apply|explore|study|measure|"
    r"calibrate|describe|identify|interpret|use|assess|simulate|design|test)\b"
    r"|(?:students?)\s+(?:will|can|should|learn)\b"
    r"|(?:этот|данный) курс\s+(?:направлен|предназначен|обучает|знакомит|охватывает)\b"
    r"|(?:изучить|научиться|сформировать|освоить|применять|развить)\b"
    r"|(?:осы|бұл) пән\b)",re.I)
def _positive_objective_prose(prose):
    # One or more bounded, independently positive complete sentences.
    # A new heading/foreign attribution cannot hide after a period or
    # inside one merged native paragraph. Ordinary domain vocabulary such
    # as "design assessment methods" is not foreign attribution.
    if not 4<=len(prose.split())<=64 or not prose.endswith("."):
        return False
    sentences=prose[:-1].split(". ")
    if not 1<=len(sentences)<=4:
        return False
    for core in sentences:
        if len(core.split())<4 or not re.fullmatch(rf"{_LETTER_WORD}(?:[ -]{_LETTER_WORD})*",core):
            return False
        lead=_OBJECTIVE_PROSE.match(core)
        if not lead:
            return False
        body=core[lead.end():].strip()
        if not body or _ATTRIBUTION_WORDS.search(body) or _FOREIGN_WEIGHT_LINK.search(body):
            return False
    return True


_RECORD_NOTICE=re.compile(r"^(?:these|the|following)\s+(?:(?:synthetic|fictional|simulation|sample|field)\s+)?records\s+"
    r"are not\s+(?:assessment scores|grades|grading data)\.?$",re.I)
# Pure numeric record payload, never arbitrary text, percentages, grade
# labels or a second course heading. Accept ordinary decimal/numeric CSV.
_NUMERIC_RECORD=re.compile(r"^record\s+(?P<num>[1-9]\d{0,6})\s*:\s*"
    r"[+-]?\d+(?:\.\d+)?(?:[ \t,;]+[+-]?\d+(?:\.\d+)?){1,200}\s*$",re.I)


def _positive_current_prefix(source,heading_index):
    """All original native paragraphs from current root to declared grade
    heading must be positively recognized. This is not merely a negative
    'no known other course heading' test or a generic course parser.
    """
    if heading_index<2:
        return False
    spans=source.spans[:heading_index]
    if any(s.locator!=f"paragraph:{i+1}" or "\n" in s.excerpt or "\r" in s.excerpt
           or not local_course_overview_scope_quote_safe(s.excerpt)
           for i,s in enumerate(spans)):
        return False
    title=spans[0].excerpt.strip()
    title_match=_ROOT.fullmatch(title)
    if not title_match or not _root_name(title_match["name"].strip()):
        return False
    objective=False;pending=False;record_phase=False;last_record=None
    metadata=set()
    for span in spans[1:]:
        line=span.excerpt.strip()
        if pending:
            if not _positive_objective_prose(line):
                return False
            objective=True;pending=False
            continue
        if header:=_OBJECTIVE.fullmatch(line):
            if objective or record_phase:
                return False
            prose=header["body"]
            if not prose:
                pending=True
            elif _positive_objective_prose(prose):
                objective=True
            else:
                return False
            continue
        if label:=_typed_metadata(line):
            if objective or record_phase or label in metadata:
                return False
            metadata.add(label)
            continue
        if notice:=_QA_NOTICE.fullmatch(line):
            if objective or record_phase or "qa_notice" in metadata or not _simple_name(notice["name"] or notice["fixture"]):
                return False
            metadata.add("qa_notice")
            continue
        if _RECORD_NOTICE.fullmatch(line):
            if not objective or record_phase:
                return False
            record_phase=True
            continue
        if record:=_NUMERIC_RECORD.fullmatch(line):
            if not objective or not record_phase:
                return False
            number=int(record["num"])
            if last_record is not None and number!=last_record+1:
                return False
            last_record=number
            continue
        return False
    return objective and not pending and (not record_phase or last_record is not None)


def merged_explicit_grade_front_conflict(title_line,objective_line):
    """Exact known root/objective lines may themselves contain a new scope.

    This negative applies to the prior P1 closed assessment grammar even
    when document extraction happens to group several lines in one chunk.
    The old safe early-objective partial remains for a *separate* later
    foreign section, but cannot expose a merged foreign heading as if part
    of a single positively scoped root objective.
    """
    # Match *all* already-admitted P1 title/heading aliases, not the
    # smaller new native rescue grammar. There is no new authority here.
    title=_LOCAL_OVERVIEW_TITLE.fullmatch(title_line)
    objective=_LOCAL_COURSE_LEVEL_HEADING.match(objective_line)
    if not title or not objective:
        return True
    return (not _root_name(title["title"].strip())
            or not _positive_objective_prose(objective_line[objective.end():].strip()))


def native_explicit_grade_prefix_conflict(source):
    """A narrow shared veto for the same native paragraph-grade shape.

    Older P1 exact outline proof can see an allowed title/objective label
    yet swallow foreign headings inside that one paragraph. For explicitly
    declared native paragraph assessment tables, require the same positive
    root-to-table proof before P1 may attribute a later grade. Other source
    layouts and legacy external routes stay unchanged.
    """
    if not source.spans or not _ROOT.fullmatch(source.spans[0].excerpt.strip()):
        return False
    named=[i for i,s in enumerate(source.spans)
           if re.fullmatch(r"paragraph:[1-9]\d{0,5}",s.locator)
           and _grade_label(s.excerpt) in _PARAGRAPH_GRADE_HEADINGS]
    return len(named)==1 and not _positive_current_prefix(source,named[0])


def explicit_paragraph_grade_answer(source,locale):
    """Return exact verified local answer only, or None.

    Existing parser verifies named categories/explicit units/total100 and
    adjacent native paragraphs; we additionally prove root-to-heading
    structure, actual selected manifest, current R3 scope, no conflicting
    full-document native grade declaration. No new provider authority.
    """
    if source.coverage!="manifest_verified" or source_conflict(source):
        return None
    scope=_current_scope(source)
    if scope is None:
        return None
    rows=tuple(dict(document_id=str(source.document_id),chunk_id=str(s.chunk_id),
                    page_or_section=s.locator,quote=s.excerpt) for s in source.spans)
    blocks=list(passages(rows))
    named=[i for i,s in enumerate(source.spans)
           if re.fullmatch(r"paragraph:[1-9]\d{0,5}",s.locator)
           and _grade_label(s.excerpt) in _PARAGRAPH_GRADE_HEADINGS]
    if len(named)!=1:
        return None
    index=named[0]
    if index>=len(blocks) or blocks[index].locator!=source.spans[index].locator or not _positive_current_prefix(source,index):
        return None
    # Native exact declared-total grammar supplies the facts. Never choose
    # a grade table from lexical relevance or numeric decoys.
    chosen=_paragraph_grade_weights(blocks,index,False)
    if not chosen:
        return None
    end=index+len(chosen)+1
    if end>=len(source.spans):
        return None
    prefix=source.spans[index:end+1]
    if any(s.locator!=f"paragraph:{i+1}" or s.end>scope
           or not local_course_overview_scope_quote_safe(s.excerpt)
           for i,s in enumerate(prefix,index)):
        return None
    signature=_grade_signature(chosen)
    explicit,ambiguous=_explicit_non_table_weights(blocks,list(lines(blocks)),False)
    all_facts,complete=grades(blocks,False,calculation=False)
    if (ambiguous or not signature or not explicit or not complete
            or _grade_signature(explicit)!=signature or _grade_signature(all_facts)!=signature):
        return None
    # Reuse existing local renderer on only the already positively proved
    # contiguous original grade table. Full-source competing proofs were
    # checked above; don't let an equivalent other section supply citations.
    selected=rows[index:end+1]
    result,coverage=structured_assessment(Plan(("grading",),locale,False),selected,
                    {"ready"},syllabus_ids={str(source.document_id)})
    if (not result or result["kind"]!="grounded" or coverage.covered!=("grading",)
            or coverage.missing or coverage.conflicts or coverage.incomplete or coverage.overflow):
        return None
    allowed={str(s.chunk_id):s for s in source.spans[index+1:end]}
    citations=[]
    for cite in result["citations"]:
        span=allowed.get(cite["chunk_id"]);quote=cite["quote"]
        if (span is None or cite["document_id"]!=str(source.document_id) or cite["page_or_section"]!=span.locator
                or not local_course_overview_scope_quote_safe(quote) or span.excerpt.count(quote)!=1):
            return None
        start=span.excerpt.index(quote)
        citations.append(Citation(span.chunk_id,span.locator,start,start+len(quote),
            sha256((span.locator+"\0"+quote).encode()).hexdigest()))
    if len(citations)!=len(chosen):
        return None
    return ValidatedAnswer("partial","grounded",result["text"],tuple(citations))
