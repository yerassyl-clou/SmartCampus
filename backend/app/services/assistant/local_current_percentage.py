"""Local-only recovery of independently coherent explicitly-percent grade rows.

A strict source proof, not broad-provider admission. Some real syllabus Word
and native-PDF tables put literal percentage rows before a neutral example or
after programme metadata. Existing legacy grammars establish the numeric
facts; this adapter adds a current-course root, hard scope, explicit per-row
units, independent signatures, exact cited bytes and competing-row vetoes.
"""
from decimal import Decimal
import re
from unicodedata import normalize

from .local_course_root import (
    _current_root,_emit,_same,_NAMED,_TITLE,_DESCRIPTION,_plain_body,_direct_course_prose,
    _COURSE_GRADE_DECLARATION,_TABLE,
    _LABEL_HEAD,_PERCENT_HEAD,_BARE_WEIGHT_HEAD,_matrix_declared,_weekly_assessment_matrix,
    _explicit_table,_safe_component_label,_GRADE_ROW_BAD,_embedded_structure,_blocked_grade_section,_course_grade_marker,_positive_grade_prefix,_adjacent_grade_role_conflict,
)
from .local_focus import _current_scope,_rows,_safe_ref,_COURSE_HEADER,_code_header
from .local_natural_answer import source_conflict
from .validate import (
    _LOCAL_OVERVIEW_TITLE,local_course_overview_scope_quote_safe,known_prompt_directive,
)
from ..grading import WEIGHT,TOTAL,_grade_label,_grade_signature,_legacy_complete_candidates,_GRADE_LABELS,_NONCURRENT_GRADE_CONTEXT
from ..syllabus_evidence import Fact,passages,lines


# Generic positively typed declaration, not a subject-name dictionary.
# This does not authorize files that are unselected, undeclared, or legacy.
# Bound this additional fallback independently of the storage cap. A
# maliciously line-dense document can still contain valid manifest bytes;
# abstain rather than expanding thousands of repeated legacy rows.
_MAX_FALLBACK_LINES = 4_096
_SYLLABUS_HEADING = re.compile(r"^(?:syllabus|course syllabus|силлабус|пән силлабусы)\s*[:.]?$",re.I)
# A rubric/subcomponent heading is not a course-grade declaration. Never
# let a remote earlier course-grade marker authorize its unrelated weights.
_SUBGRADE_HEAD = re.compile(r"^(?:(?:(?:detailed|individual|assessment|grading|marking|project|exam|assignment|lab)\s+)*(?:rubric|rubrics|subcomponents?|scoring criteria)|"
    r"(?:рубрика|критерии оценивания) (?:отдельн\w+|лабораторн\w+|проект\w*|задани\w*))\b",re.I)
_GENERIC_GRADE_HEAD = re.compile(r"^(?:(?:(?:course|final|overall)\s+)?(?:assessment|grading|evaluation)(?:\s+(?:criteria|parameters|breakdown|components?|weights?|system|policy))?(?:\s+(?:and|&)\s+(?:assessment|grading|evaluation)(?:\s+(?:criteria|parameters|breakdown|components?|weights?|system|policy))?)?|распределение баллов|веса оценивания|система оценивания)\s*[:.]?$",re.I)
_COURSE_LEVEL_GRADE_HEAD = re.compile(r"^(?:(?:course|overall|final)\s+(?:assessment|grading|evaluation)(?:\s+(?:criteria|parameters|breakdown|components?|weights?|system|policy))?(?:\s+(?:and|&)\s+(?:assessment|grading|evaluation)(?:\s+(?:criteria|parameters|breakdown|components?|weights?|system|policy))?)?|распределение баллов|веса оценивания|система оценивания)\s*[:.]?$",re.I)
_NUMBERED_HEADING = re.compile(r"^\s*\d{1,2}(?:\.\d{1,2})*\s*[.)-]?\s+")
# An ordinary institutional approval date is not a course identifier.
# The code scanner otherwise reads "On 12 .09.2026, protocol №42" as
# a letters+digits course code. Recognize only this typed, valid date row,
# in explicit early Approved metadata, without relaxing arbitrary codes.
_APPROVAL_PROTOCOL=re.compile(r"^on\s+(?P<day>\d{1,2})\s*\.\s*(?P<month>\d{1,2})\s*\.\s*(?P<year>\d{2}|\d{4})\s*,\s*protocol\s*(?:№|No\.?)\s*\d{1,6}$",re.I)
_APPROVED=re.compile(r"^approved\s*[:.]?$",re.I)


def _unproved_before_syllabus(prior):
    from datetime import date
    approved=False; protocol=False
    for text,*_ in prior:
        # Keep № (NFKC rewrites it as No) for this exact official marker.
        line=' '.join(text.split())
        if _APPROVED.fullmatch(line):
            approved=True;continue
        match=_APPROVAL_PROTOCOL.fullmatch(line)
        if approved and not protocol and match:
            try:
                year=int(match['year'])
                date(year if len(match['year'])==4 else 2000+year,int(match['month']),int(match['day']))
            except ValueError:return True
            protocol=True;continue
        if _code_header(normalize('NFKC',line).casefold()):
            return True
    return False


def _head(text):
    return _NUMBERED_HEADING.sub('',normalize('NFKC',text)).strip()


def _bounds(source,passage,by_id):
    intervals=[]
    for ref in passage.refs:
        checked=_safe_ref(source,ref,by_id,len(source.full_text))
        if checked is None:return None
        i,a,b=checked
        intervals.append((source.spans[i].start+a,source.spans[i].start+b))
    return (min(a for a,_ in intervals),max(b for _,b in intervals)) if intervals else None


def _structural_lines(source,blocks,by_id):
    # Native PDF may pack multiple headings into one manifested span. Only
    # inspect the exact unique original line and its own cited coordinates,
    # not a normalized composite or a new synthetic manifest.
    for block in blocks:
        for hit in re.finditer(r"[^\r\n]+",block.text):
            text=hit[0].strip()
            if not text:continue
            passage=block.excerpt(*hit.span())
            if passage.text.strip()!=text:continue
            bounds=_bounds(source,passage,by_id)
            if bounds is not None:yield text,passage,*bounds


def _start(block,by_id):
    return min(by_id[r['chunk_id']][1].start for r in block.refs)


def _end(block,by_id):
    return max(by_id[r['chunk_id']][1].end for r in block.refs)


def _positive_course_start(source,records,course_title,by_id,existing):
    if existing is not None and existing.name is not None and existing.anchor is not None:
        return _start(existing.anchor,by_id), existing.scope
    # An explicit Syllabus followed by its own actual title and independently
    # repeated named course identifies a current root after institutional
    # metadata. Do not permit a later second syllabus after substantive
    # current-course content. Every record retains exact original bounds.
    first=records[:80]
    for i,(text,_,start,end) in enumerate(first[:40]):
        if not _SYLLABUS_HEADING.fullmatch(_head(text)) or i+1>=len(first):
            continue
        title=first[i+1][0].strip()
        if (not 2<=len(title)<=120 or '\n' in title or '|' in title or ';' in title
                or not any(ch.isalpha() for ch in title) or not local_course_overview_scope_quote_safe(title)):
            continue
        # Scan ALL original prefix lines, even repeated/ambiguous lines
        # that could not themselves be cited as positive structural records.
        prior_lines=[raw.strip() for raw in source.full_text[:start].splitlines() if raw.strip()]
        if _unproved_before_syllabus([(raw,) for raw in prior_lines]):continue
        if any(_DESCRIPTION.match(_head(prior)) or _NAMED.fullmatch(prior)
               or _direct_course_prose(prior) or _TITLE.fullmatch(prior)
               or _GENERIC_GRADE_HEAD.fullmatch(_head(prior)) for prior in prior_lines):
            continue
        competing=False
        for later,*_ in first[i+2:]:
            named=_NAMED.fullmatch(later)
            typed=_TITLE.fullmatch(later) or _LOCAL_OVERVIEW_TITLE.fullmatch(later)
            if ((named and _same(named[1],title)) or (typed and typed['title'] and _same(typed['title'],title))):
                return start,len(source.full_text)
            if named or typed and typed['title'] or _embedded_structure(later,title):
                competing=True;break
        if not competing and _same(title,course_title) and any(_direct_course_prose(later)
                    or _DESCRIPTION.fullmatch(_head(later)) and
                       (body:=_DESCRIPTION.fullmatch(_head(later))['body']) and _plain_body(body)
                    for later,*_ in first[i+2:i+24]):
            return start,len(source.full_text)
    # Early positively-typed syllabus or course objective/description
    # within the existing stronger current-root boundary. A corresponding
    # course-level heading and assessment marker are independently required
    # before any grade rows below.
    if existing is not None:
        for i,(text,_,start,end) in enumerate(first):
            if end>existing.scope:break
            head=_DESCRIPTION.fullmatch(_head(text))
            if _direct_course_prose(text) or head and head['body'] and _plain_body(head['body']):
                return start,existing.scope
            if (head and not head['body'] and i+1<len(first) and
                    first[i+1][3]<=existing.scope and _plain_body(first[i+1][0])):
                return start,existing.scope
            if _SYLLABUS_HEADING.fullmatch(_head(text)) and not _unproved_before_syllabus(
                    [(raw.strip(),) for raw in source.full_text[:start].splitlines()]):
                return start,existing.scope
    return None


def _explicit_percentage_rows(facts,*,allow_laboratory_alias=False):
    """No points, inferred missing weights, or unit-free cells in this lane."""
    signature=_grade_signature(facts)
    if (signature is None or not 2<=len(signature)<=14 or len({x[0] for x in signature})!=len(signature)
            or any(unit!='%' or not 0<=value<100 for _,unit,value in signature)
            or sum(value>0 for _,_,value in signature)<2
            or sum(value for _,_,value in signature)!=Decimal(100)):
        return None
    for fact in facts:
        label,_,value=fact.text.rpartition(' — ')
        matching=[]
        for row in fact.evidence:
            match=WEIGHT.fullmatch(row.text.strip())
            # The strict existing map already identifies "Laboratory work"
            # as a lab. Admit that exact synonym only in this local grading
            # reader; the original scope/grade-role proof still follows.
            laboratory=(allow_laboratory_alias and match is not None
                        and _grade_label(match[1])=="laboratory work"
                        and local_course_overview_scope_quote_safe(match[1]))
            if (match and match[3]=='%' and (_safe_component_label(match[1],False) or laboratory)
                    and not _GRADE_ROW_BAD.search(match[1]) and not TOTAL.fullmatch(match[1])
                    and _grade_signature((fact,))==_grade_signature((Fact(f'{match[1]} — {match[2]}%',(row,)),))):
                matching.append(row)
        if not matching:
            return None
    return signature


_WEEKLY_SCHEDULE_HEAD = re.compile(r"^(?:weeks?|недел\w*|апта\w*)$",re.I)
_WEEKLY_SCHEDULE_TOTAL = re.compile(r"^(?:total|итого|жалпы)$",re.I)
_ATTENDANCE_THRESHOLD = re.compile(r"^(?:class\s+)?attendance\s+must\s+be\s+more\s+than\s+([0-9]{1,3}(?:[.,][0-9]{1,2})?)\s*%\s*[.]?$",re.I)
_RU_ATTENDANCE_THRESHOLD = re.compile(r"^посещаемость\s+должна\s+быть\s+выше\s+([0-9]{1,3}(?:[.,][0-9]{1,2})?)\s*%\s*[.]?$",re.I)
_SCHEDULE_NUMBER = re.compile(r"^(?:[0-9]{1,4}(?:[.,][0-9]{1,2})?|\*)?$")
_SCHEDULE_ORDINAL = re.compile(r"^[1-9][0-9]?[.)]?$")


def _percent_token(text):
    return '%' in normalize('NFKC',text) or '٪' in text


def _merged_nonpercent_weekly_schedule(group):
    """Recognize, but never use, a native two-row weekly points schedule.

    The only percentage in this known exact shape is a literal attendance
    eligibility threshold, not an assessment weight. Require the distinct
    merged headings, repeated ordinal/criteria labels and monotone week
    columns, physical rows, purely numeric/empty points and a single exact
    policy. A true declared percentage table or any extra percent fails.
    """
    if not 5<=len(group)<=18:return False
    cells=[[value.strip() for value in row.text.split('|')] for row in group]
    top,second,*data=cells
    if (len(top)!=4 or not _matrix_declared(top) or not _WEEKLY_SCHEDULE_HEAD.fullmatch(top[2])
            or not _WEEKLY_SCHEDULE_TOTAL.fullmatch(top[3]) or not 7<=len(second)<=23
            or [value.casefold() for value in second[:2]]!=[value.casefold() for value in top[:2]]
            or not _WEEKLY_SCHEDULE_TOTAL.fullmatch(second[-1])):
        return False
    week_cells=second[2:-1]
    if not all(re.fullmatch(r"[0-9]{1,2}",value) for value in week_cells):
        # Word may merge only the terminal two adjacent week labels into
        # one literal integer cell (e.g. ... 14, 15, 1617). Recognize the
        # exact sequential layout, not an arbitrary large week or inferred
        # date. No week fact is emitted from this schedule classifier.
        terminal=len(week_cells)
        if (week_cells[:-1]!=[str(i) for i in range(1,terminal)] or
                week_cells[-1]!=str(terminal)+str(terminal+1) or not 4<=terminal<=20):
            return False
        weeks=list(range(1,terminal+2))
    else:
        weeks=list(map(int,week_cells))
    if (len(weeks)<4 or weeks[0]!=1 or weeks[-1]>52
            or any(not 1<=b-a<=3 for a,b in zip(weeks,weeks[1:]))):return False
    threshold=False;ordinals=set()
    for index,row in enumerate(data):
        if len(row)<2 or not _SCHEDULE_ORDINAL.fullmatch(row[0]) or not row[1]:return False
        ordinal=int(row[0].rstrip('.)'))
        if ordinal in ordinals:return False
        ordinals.add(ordinal)
        if any(_percent_token(cell) for cell in row):
            match=_ATTENDANCE_THRESHOLD.fullmatch(row[1]) if len(row)==2 else None
            if threshold or match is None or not 0<=Decimal(match[1].replace(',','.'))<=100:return False
            threshold=True;continue
        # A shortened final activity row is ordinary schedule layout,
        # not a missing final percentage. No `%`/weights in any header
        # or numeric/empty point cell are tolerated.
        if (len(row)!=len(second) and not (index==len(data)-1 and 3<=len(row)<=5)):
            return False
        if not all(_SCHEDULE_NUMBER.fullmatch(cell) for cell in row[2:]):return False
        if not local_course_overview_scope_quote_safe(row[1]):return False
    return threshold


def _contiguous_page_grade_refs(source, facts, by_id, scope):
    """One exact citation for contiguous proven weight lines on an OCR page.

    Native PDF ingestion often stores percentage rows separately, while
    verified full-page OCR keeps them in a single physical page span. The
    history schema allows one citation per chunk. Widen only across blank
    separators between independently proven grade rows, never across
    a qualifier, policy, another table or other non-whitespace material.
    """
    groups={}
    for fact in facts:
        for row in fact.evidence:
            for ref in row.refs:
                interval=_safe_ref(source,ref,by_id,scope)
                if interval is None:return None
                i,a,b=interval
                if re.fullmatch(r"page:[1-9]\d*",source.spans[i].locator):
                    groups.setdefault(i,set()).add((a,b))
    merged={}
    for i,parts in groups.items():
        if len(parts)<=1:continue
        span=source.spans[i]
        start,end=sorted(parts)[0]
        for a,b in sorted(parts)[1:]:
            if a>end and span.excerpt[end:a].strip():return None
            end=max(end,b)
        quote=span.excerpt[start:end]
        if (len(quote)>800 or span.excerpt.count(quote)!=1
                or not local_course_overview_scope_quote_safe(quote)):
            return None
        merged[str(span.chunk_id)]=quote
    return merged


def _incomplete_current_percent_rows(source,source_lines,records,by_id,begin,scope):
    """One explicitly headed, contiguous run of positively cited known rows.

    A missing total can leave useful component evidence. An inconsistent
    total, second declaration, malformed row, qualifier, or intervening
    material cannot. Read the original text (not just the citable rows) so
    an ambiguous/repeated line cannot disappear before this decision.
    """
    if not 0<=begin<scope<=len(source.full_text):
        return None
    original=[]
    for hit in re.finditer(r"[^\r\n]+",source.full_text[begin:scope]):
        raw=hit[0]; text=raw.strip()
        if text:
            start=begin+hit.start()+len(raw)-len(raw.lstrip())
            original.append((text,start,start+len(text)))
    heads=[(t,a,b) for t,a,b in original if _COURSE_LEVEL_GRADE_HEAD.fullmatch(_head(t))]
    if len(heads)!=1:return None
    head=heads[0]
    if len([1 for t,_,a,b in records if (t,a,b)==head])!=1:return None
    by_bounds={}
    for row in source_lines:
        bounds=_bounds(source,row,by_id)
        if bounds is not None:by_bounds.setdefault(bounds,[]).append(row)
    seen=set();facts=[];total=Decimal(0);ended=False;policy=False;previous_native_row=None
    for text,a,b in original:
        if a<head[2]:continue
        if (_NONCURRENT_GRADE_CONTEXT.search(text) or _SUBGRADE_HEAD.match(_head(text))
                or _GENERIC_GRADE_HEAD.fullmatch(_head(text)) or TOTAL.match(text)):
            return None
        if m:=(_ATTENDANCE_THRESHOLD.fullmatch(text) or _RU_ATTENDANCE_THRESHOLD.fullmatch(text)):
            if not facts or policy or not 0<=Decimal(m[1].replace(",","."))<=100:return None
            policy=True;ended=True;continue
        match=WEIGHT.fullmatch(text)
        if match:
            name,value,unit=match.groups()
            key=_GRADE_LABELS.get(_grade_label(name))
            if key is not None:
                n=Decimal(value.replace(",","."))
                exact=by_bounds.get((a,b),[])
                if (ended or unit!="%" or key in seen or not 0<n<100
                        or not _safe_component_label(name,False) or _GRADE_ROW_BAD.search(name)
                        or len(exact)!=1 or len(exact[0].refs)!=1
                        or not re.fullmatch(r"(?:page:[1-9]\d*(?:,row:[1-9]\d*)?|paragraph:[1-9]\d*)",
                                            exact[0].locator)):
                    return None
                # Native PDF extracts adjacent grade rows with physical
                # page:*,row:* locators. Preserve that exact sequence, not
                # just their textual order. OCR full-page spans stay whole.
                native=re.fullmatch(r"page:([1-9]\d*),row:([1-9]\d*)",exact[0].locator)
                here=tuple(map(int,native.groups())) if native else None
                if facts and (here is not None or previous_native_row is not None):
                    if (here is None or previous_native_row is None
                            or here!=(previous_native_row[0],previous_native_row[1]+1)):
                        return None
                previous_native_row=here
                seen.add(key);total+=n
                facts.append(Fact(f"{name} — {value}%",(exact[0],)))
                continue
        # No unknown/ambiguous numeric percentages may be omitted.
        if _percent_token(text) or not facts:return None
        ended=True
    if not 1<=len(facts)<=14 or not 0<total<100:return None
    return _grade_signature(facts),facts


def local_current_percent_answer(source,locale,course_title,*,allow_partial=False,incomplete_fields=None,complete_percent_fields=None,before_benign_suffix=False):
    if (locale not in ('en','ru','kk') or source.coverage!='manifest_verified'
            or source.full_text.count('\n')+1>_MAX_FALLBACK_LINES
            or known_prompt_directive(source.full_text)):
        return None
    bounded=None
    if before_benign_suffix is True:
        from .local_grade_prefix import benign_grade_prefix_scope
        bounded=benign_grade_prefix_scope(source,course_title)
        if bounded is None:return None
    elif source_conflict(source,local_prefix=True):
        return None
    by_id={str(span.chunk_id):(i,span) for i,span in enumerate(source.spans)}
    scope=_current_scope(source)
    if scope is None:return None
    if bounded is not None:scope=min(scope,bounded)
    if allow_partial is True and before_benign_suffix is False:
        # A narrow local grade proof over original Kazakh page text. Do not
        # change generic course root/overview grammar or candidate send rules.
        from .local_kazakh_page_grade import local_kazakh_page_grade_answer
        kk=local_kazakh_page_grade_answer(source,locale,course_title,scope=scope,
                                          incomplete_fields=incomplete_fields)
        if kk is not None:return kk
    blocks=tuple(passages(_rows(source)))
    existing=_current_root(source,course_title,allow_untitled=True)
    records=list(_structural_lines(source,blocks,by_id))
    proved=_positive_course_start(source,records,course_title,by_id,existing)
    if proved is None:return None
    begin,extent=proved
    if existing is None or existing.scope<=begin:
        # A pre-root approval/protocol line cannot suppress the explicitly
        # repeated real syllabus title, but it also cannot cause us to
        # discard the stronger root/foreign/rubric boundaries after it.
        # Rescan the SAME original manifested source from the exact
        # standalone block boundary, never from a newly forged manifest.
        if not any(_start(block,by_id)==begin and _SYLLABUS_HEADING.fullmatch(_head(block.text.strip())) for block in blocks):
            return None
        rooted=_current_root(source,course_title,allow_untitled=True,start_at=begin)
        if rooted is None or rooted.name is None or rooted.scope<=begin:return None
        extent=min(extent,rooted.scope)
    else:
        extent=min(extent,existing.scope)
    scope=min(scope,extent)
    if not begin<scope:return None
    selected=[b for b in blocks if _start(b,by_id)>=begin and _end(b,by_id)<=scope]
    # All candidate rows lie after proved current syllabus root and before
    # actual subordinate/example/foreign boundary. No prefix slicing is
    # reclassified as a new manifest or external prompt.
    source_lines=[line for line in lines(blocks) if (bounds:=_bounds(source,line,by_id)) is not None
                  and begin<=bounds[0] and bounds[1]<=scope]
    if not source_lines:return None
    candidates=[];all_percent_signatures=set();legacy_complete=False
    for facts in _legacy_complete_candidates(source_lines,False):
        legacy_complete=True
        raw_signature=_grade_signature(facts)
        if raw_signature and all(unit=='%' for _,unit,_ in raw_signature):
            all_percent_signatures.add(raw_signature)
        sig=_explicit_percentage_rows(facts,allow_laboratory_alias=allow_partial is True and before_benign_suffix is False)
        if sig is not None:candidates.append((sig,facts))
    partial=False
    if candidates and len(all_percent_signatures)==1:
        signature,facts=candidates[0]
    elif allow_partial is True and not legacy_complete and not all_percent_signatures and not candidates:
        incomplete=_incomplete_current_percent_rows(source,source_lines,records,by_id,begin,scope)
        if incomplete is None:return None
        signature,facts=incomplete
        if signature is None:return None
        partial=True
    else:return None
    grade_bounds=[_bounds(source,row,by_id) for fact in facts for row in fact.evidence]
    if not grade_bounds or any(bounds is None for bounds in grade_bounds):return None
    grade_start=min(bounds[0] for bounds in grade_bounds)
    prior=[text for text,_,a,b in records if begin<=a and b<=grade_start]
    # On a positive named root or explicit syllabi, require a genuine course
    # objective/description and a course-assessment declaration before the
    # percentage component rows. A generic title/folder is insufficient.
    course_context=any(_COURSE_HEADER.fullmatch(_head(text)) or _DESCRIPTION.fullmatch(_head(text))
        or _NAMED.fullmatch(text) or _direct_course_prose(text) for text in prior)
    grade_markers=[text for text in prior if _COURSE_LEVEL_GRADE_HEAD.fullmatch(_head(text))
                   or _course_grade_marker(text)]
    if not course_context or not grade_markers:return None
    # Arithmetic proof does not establish the table's role. The complete
    # label is reserved for a positive course-grade marker, with no
    # subordinate/negated boundary before the rows.
    preceding=source.full_text[begin:grade_start].rstrip().splitlines()
    course_percent=not partial and bool(preceding and _course_grade_marker(preceding[-1])
                                      and _positive_grade_prefix(source.full_text[begin:grade_start],course_title))
    # Inspect the real original interval, including repeated or otherwise
    # uncitable same-span headings omitted from positive structural records.
    # A subordinate rubric never becomes the course's overall grading just
    # because a later heading says generic "Grading". Reject rather than
    # re-open the current root or choose the convenient complete run.
    prefix=source.full_text[begin:grade_start]
    if (_blocked_grade_section(prefix)
            or _adjacent_grade_role_conflict(source,max(bounds[1] for bounds in grade_bounds))
            or any(_SUBGRADE_HEAD.match(_head(raw)) for raw in prefix.splitlines())):
        return None
    # Do not ignore a second malformed explicitly %-declared assessment
    # table. Workload/points matrices are not percentage tables and cannot
    # be a source of converted values here.
    groups={}
    for block in selected:
        if match:=_TABLE.fullmatch(block.locator):groups.setdefault(match[1],[]).append(block)
    for group in groups.values():
        if not any(_percent_token(block.text) for block in group):continue
        # A native row and a split legacy row have different locators; do
        # not treat missing/repeated/out-of-order cells as adjacent evidence.
        last=0
        for block in group:
            match=_TABLE.fullmatch(block.locator)
            row_number=int(match[2]); locators=[ref['page_or_section'] for ref in block.refs]
            if row_number<=last or (last and row_number!=last+1) or locators not in (
                    [block.locator],[f'{block.locator},cell:{i}' for i in range(1,len(locators)+1)]):
                return None
            last=row_number
        cells=[v.strip() for v in group[0].text.split('|')]
        matrix=_matrix_declared(cells)
        declared=matrix or len(cells)>=2 and bool(_LABEL_HEAD.fullmatch(cells[0])) and any(
            _PERCENT_HEAD.fullmatch(v) or _BARE_WEIGHT_HEAD.fullmatch(v) for v in cells[1:])
        if not declared:continue
        if matrix and _merged_nonpercent_weekly_schedule(group):
            continue  # no % assessment facts or units to merge/compare
        other=_weekly_assessment_matrix(group) if matrix else _explicit_table(group)
        if not other or _grade_signature(other)!=signature:return None
    # A second literal value for the same explicit category cannot be
    # dismissed just because it does not add up to a complete breakdown.
    values={label:value for label,_,value in signature}
    from ..grading import _GRADE_LABELS
    for line in source_lines:
        match=WEIGHT.fullmatch(line.text.strip())
        if match and match[3]=='%' and not TOTAL.fullmatch(match[1]):
            raw=_grade_label(match[1]);key=_GRADE_LABELS.get(raw,raw)
            if key in values and values[key]!=Decimal(match[2].replace(',','.')):return None
    merged=_contiguous_page_grade_refs(source,facts,by_id,scope)
    if merged is None:return None
    output=[]
    for fact in facts:
        refs=tuple(ref for row in fact.evidence for ref in row.refs)
        if not refs:return None
        for ref in refs:
            checked=_safe_ref(source,ref,by_id,scope)
            if checked is None:return None
            i,start,end=checked
            if source.spans[i].start+start<begin:return None
        # Legacy grammar already preserves exact labels, source values and
        # percent units. Use its English rendered labels with localized
        # heading; original excerpts are never translated or fabricated.
        refs=tuple(dict(ref,quote=merged[ref['chunk_id']])
                   if ref['chunk_id'] in merged else ref for ref in refs)
        output.append((fact.text,refs))
    heading=({"en":"Confirmed assessment percentages; the complete breakdown could not be verified:",
              "ru":"Подтверждённые доли оценивания; полное распределение не подтверждено:",
              "kk":"Расталған бағалау үлестері; толық бөлініс расталмады:"} if partial else
             {"en":"Confirmed assessment percentages (not verified as the overall course grade):",
              "ru":"Подтверждённые доли оценивания (не подтверждены как общая оценка курса):",
              "kk":"Расталған бағалау үлестері (пәннің жалпы бағасы екені расталмады):"} if not course_percent else
             {"en":"Confirmed assessment percentages in this syllabus (sum 100%):",
             "ru":"Подтверждённые доли оценивания из силлабуса (сумма 100%):",
             "kk":"Силлабустағы расталған бағалау үлестері (жалпы 100%):"})[locale]
    answer=_emit(source,locale,heading,output,scope)
    from .grade_context import contradicted_grades
    if answer is not None and contradicted_grades(source,course_title,answer):return None
    if answer is not None:
        if not course_percent and incomplete_fields is not None:
            incomplete_fields.add("grading")
        elif course_percent and complete_percent_fields is not None:
            # The complete candidate passed _explicit_percentage_rows:
            # original percentage rows, arithmetic sum 100 and safe scope.
            complete_percent_fields.add("grading")
    return answer
