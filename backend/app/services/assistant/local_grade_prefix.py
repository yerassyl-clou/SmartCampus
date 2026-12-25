"""Local-only proof of a named course grade before a closed benign suffix.

Neither the original scope nor whole-source routing is reopened. A grade
behind any prefix cutoff is never considered here.
"""
import time
from .context import FullSyllabusContext
from .local_focus import _current_scope,_LOCAL_OVERVIEW_TITLE,_code_header,_COURSE_CODE_LABEL,_TITLE_CELL
from .local_natural_answer import _source_conflict,_benign_grade_suffix_heading
from .local_course_root import (
    _current_root,catalogue_identity_conflict,_grade_heading,_task_table_role,_different_assessment_target,
    _NEGATED_GRADE_DECLARATION,_TABLE_ROLE_WORD,_HEADERLESS_PRIOR_USE,
    _HEADERLESS_ORIGIN,_HEADERLESS_TABLE_STATUS,_NONCURRENT_GRADE_CONTEXT,
)
from .local_noncurrent_section import _section_start,_PAST,_PERIOD_OR_RESOURCE
from .local_legacy_grade_shape import recognizable_legacy_grade_layout
from .validate import _LOCAL_NO_PREREQ_METADATA,_LOCAL_OVERVIEW_ALTERNATE_COURSE
import re


_GRADE_AUTHORITY_REF=re.compile(r"\b(?:this|that|the preceding|the above|the)\s+(?:course\s+)?(?:assessment|grading|grade|weights)\b",re.I)
# Direct grade attribution is not merely a competing source heading.
# Withhold an unproved foreign/named origin rather than treating the
# absence of a recognized title label as current-course authority.
_GRADE_FOREIGN_ROLE=re.compile(
    r"\b(?:another|other|different|foreign|unrelated)\s+(?:course|subject|syllabus)|"
    r"\bbelongs?\s+to\s+(?!(?:this|the current|our)\s+course\b)\S|"
    r"\b(?:друг\w*|чуж\w*|ин\w*)\s+(?:курс\w*|дисциплин\w*|силлабус\w*)|"
    r"\b(?:басқа|өзге)\s+(?:пән\w*|курс\w*|силлабус\w*)",re.I)



def benign_grade_prefix_scope(source,course_title):
    if (type(source) is not FullSyllabusContext or source.coverage!="manifest_verified"
            or recognizable_legacy_grade_layout(source) or catalogue_identity_conflict(source)):
        return None
    scope=_current_scope(source)
    root=_current_root(source,course_title,allow_untitled=True)
    if scope is None or root is None:
        return None
    end=min(scope,root.scope)
    if not 0<end<len(source.full_text) or source.full_text[end-1]!="\n":
        return None
    suffix_start=end
    suffix=source.full_text[end:].splitlines()
    if not suffix or not _benign_grade_suffix_heading(suffix[0]):
        # Native PDF may place an attendance policy and subsequent section
        # label in the same stored span. The root reader closes that entire
        # span; the line reader identifies the later benign heading. Do not
        # extend the citation boundary, or accept arbitrary text in the gap.
        from .local_current_percentage import _ATTENDANCE_THRESHOLD,_RU_ATTENDANCE_THRESHOLD
        gap=source.full_text[end:scope].strip()
        if (not end<scope or not any(span.start==end and scope<span.end for span in source.spans)
                or not (_ATTENDANCE_THRESHOLD.fullmatch(gap) or _RU_ATTENDANCE_THRESHOLD.fullmatch(gap))):
            return None
        suffix_start=scope
        suffix=source.full_text[scope:].splitlines()
        if not suffix or not _benign_grade_suffix_heading(suffix[0]):return None
    # The actual formal title witness is before both cutoffs. A native
    # PDF's first paragraph may contain the full typed title as a line;
    # require an exact unique original label, not an inferred folder name.
    by_id={str(span.chunk_id):span for span in source.spans}
    if root.name is not None and root.anchor is not None:
        if any(by_id[ref["chunk_id"]].end>end for ref in root.anchor.refs):return None
        observed_name=root.name
    else:
        labels=[]
        for span in source.spans[:24]:
            if span.end>end:break
            for line in span.excerpt.splitlines():
                if title:=_LOCAL_OVERVIEW_TITLE.fullmatch(line.strip()):
                    if title["title"] and span.excerpt.count(line.strip())==1:
                        labels.append(title["title"])
        if len(labels)!=1:return None
        observed_name=labels[0]
    # Run the complete existing conflict scanner; exempt only explicit
    # known benign section headings AFTER the original verified boundary.
    # Every alternate title/code, stale, directive and foreign veto survives.
    if _source_conflict(source,local_prefix=True,benign_suffix_start=suffix_start):
        return None
    deadline=time.monotonic()+.3
    lines=[];offset=0
    for raw in source.full_text.splitlines(keepends=True):
        start=offset;offset+=len(raw);line=raw.strip()
        if line:lines.append((start,line))
    for i,(start,line) in enumerate(lines):
        if time.monotonic()>=deadline:return None
        if start>=end:
            # Even an unlabelled/split lowercase code or a one-word title
            # in the excluded section is unproved identity, not a benign
            # schedule heading. This new local proof is stricter, never
            # a reason to disregard a potential later alternate identity.
            key=line.casefold()
            joined=lines[i-1][1].casefold()+" "+key if i else key
            if (_code_header(key) or _COURSE_CODE_LABEL.fullmatch(key)
                    or _LOCAL_OVERVIEW_TITLE.fullmatch(key) or _TITLE_CELL.fullmatch(key)
                    or i and re.fullmatch(r"[a-z]{2,10}",lines[i-1][1].casefold())
                    and re.match(r"^\d{2,4}",key) and _code_header(joined)):
                return None
        pair=line+" "+lines[i+1][1] if i+1<len(lines) else line
        for candidate in (line,pair):
            if (_task_table_role(candidate) or _NEGATED_GRADE_DECLARATION.match(_grade_heading(candidate))
                    or _LOCAL_OVERVIEW_ALTERNATE_COURSE.search(candidate)
                    or _different_assessment_target(candidate,observed_name)):
                return None
            if _TABLE_ROLE_WORD.search(candidate) or _GRADE_AUTHORITY_REF.search(candidate):
                words=re.findall(r"[^\W\d_]+",candidate)
                if (_HEADERLESS_PRIOR_USE.search(candidate) or _HEADERLESS_ORIGIN.search(candidate)
                        or _HEADERLESS_TABLE_STATUS.search(candidate) or _NONCURRENT_GRADE_CONTEXT.search(candidate)
                        or _GRADE_FOREIGN_ROLE.search(candidate)
                        or any(_PAST.fullmatch(w) for w in words) and any(_PERIOD_OR_RESOURCE.fullmatch(w) for w in words)):
                    return None
            # Reject semantic historical/reference declarations anywhere,
            # except an exact recognized forward teaching heading at/after
            # the already established boundary or exact prerequisite metadata.
            if _section_start(candidate) is not None:
                if start>=suffix_start and _benign_grade_suffix_heading(line):continue
                if i<4 and _LOCAL_NO_PREREQ_METADATA.fullmatch(line):continue
                return None
    return end
