"""Last-resort, single-pass classification after a *known* CF citation mismatch.

No networking, new source selection, DB writes, retries or logging of model content.
Never called on failed transport, invalid JSON/schema, truncation or an unsafe
citation. The fallback's delivery-only outcome is NOT part of the model schema.
"""
from dataclasses import replace
import json
import re
from unicodedata import normalize

from . import validate as v
from .local_natural_answer import source_conflict
from .local_natural_intents import natural_intent

WARNING = {
    "en": "Unverified AI overview. SmartCampus could not match the citations to this syllabus. Check the original before relying on this summary.",
    "ru": "Непроверенный обзор ИИ. SmartCampus не смог сопоставить цитаты с этим силлабусом. Сверьте обзор с оригиналом.",
    "kk": "Тексерілмеген ЖИ шолуы. SmartCampus дәйексөздерді осы силлабустан растай алмады. Шолуды түпнұсқамен салыстырыңыз.",
}
DRAFT_TERMS = {
    "en": "Terms the AI matched to the text (not confirmed as course content):",
    "ru": "Термины, которые ИИ сопоставил с текстом (не подтверждены как содержание курса):",
    "kk": "ЖИ мәтінмен сәйкестендірген терминдер (пән мазмұны ретінде расталмаған):",
}
PARTIAL = {
    "en": "Only the points with verified citations are shown. Other points could not be matched to this syllabus.",
    "ru": "Показаны только пункты с проверенными цитатами. Остальные пункты не удалось подтвердить по этому силлабусу.",
    "kk": "Тек дәйексөздері расталған тармақтар көрсетілді. Қалған тармақтар осы силлабустан расталмады.",
}
LOCAL = {
    "en": "The AI reply could not be verified. Local excerpts from the selected syllabus (no new AI request):",
    "ru": "Ответ ИИ не удалось подтвердить. Локальные выдержки из выбранного силлабуса (без нового запроса к ИИ):",
    "kk": "ЖИ жауабы расталмады. Таңдалған силлабустан жергілікті үзінділер (ЖИ-ге жаңа сұрау жіберілген жоқ):",
}
# The unverified lane is a plain-text *topic overview*, not an alternate
# facts channel. Only topic-list clauses, not arbitrary narrative, instructions,
# names/contacts, policies, conditions, dates, grades or model reasoning.
_LEADS = {
    "en": re.compile(r"(?:the |this )?course (?:covers|explores|introduces|focuses on)|students (?:study|explore|learn about)", re.I),
    "ru": re.compile(r"(?:этот )?курс (?:охватывает|рассматривает|знакомит с|посвящ[её]н)|на курсе (?:изучают|изучаются|вы изучите|мы изучим|рассматриваются)|студенты (?:изучают|знакомятся с)", re.I),
    "kk": re.compile(r"(?:бұл )?(?:пәнде|курста) (?:студенттер )?", re.I),
}
_END_KK = re.compile(r" (?:қарастырылады|оқытылады|зерттеледі|үйренеді|оқиды)$",re.I)
_SEP = re.compile(r"\s*,\s*(?:(?:and|и|және)\s+)?|\s+(?:and|и|және)\s+",re.I)
# No arbitrary generated clauses. Every displayed noun phrase must be present
# in a safely scoped academic topic/title cell. A small multilingual glossary
# also accepts common translations when the corresponding source term exists.
_TOPIC = re.compile(r"(?:(?:course )?topics?|темы(?: курса)?|(?:пәннің )?тақырыптар[ы]?)\s*:\s*(.+)",re.I)
_NON_CURRENT_TOPIC = re.compile(
    r"\b(?:exclud\w*|omitted|out of scope|outside (?:the |this )?(?:course|scope)|"
    r"not (?:covered|taught|studied|included|part of|study|cover|teach|include)|prerequisites?|pre[- ]requisites?|"
    r"for reference only|removed from (?:the |this )?(?:course|class|curriculum|syllabus)|"
    r"not in (?:this|the current|the selected) (?:course|subject|syllabus)|"
    r"(?:another|other|different|previous|prior|sample|example|hypothetical|mock|historical|archived|draft|reference)"
    r"\s+(?:course|subject|syllabus|module|topics?|version)|"
    r"исключ\w*|не (?:входит|входят|изуча\w*|рассматрива\w*)|пререквизит\w*|"
    r"(?:прошл\w*|предыдущ\w*|смежн\w*|друг\w*|пример)\s+(?:курс\w*|силлабус\w*|дисциплин\w*|предмет\w*)|"
    r"(?:басқа|алдыңғы|үлгі)\s+(?:пән\w*|курс\w*|силлабус\w*)|"
    r"қамтылмай\w*|қарастырылмай\w*|оқытылмай\w*|пререквизит\w*)\b",re.I,
)
_GLOSSARY = (
    ("prototyping", "прототипирование", "прототипированию", "прототиптеу"),
    ("interaction design", "дизайн взаимодействия", "дизайну взаимодействия", "өзара әрекеттесу дизайны"),
    ("user research", "исследования пользователей", "исследование пользователей", "пайдаланушыны зерттеу"),
    ("usability testing", "тестирование удобства использования", "юзабилити-тестирование", "қолайлылықты тестілеу"),
    ("web development", "веб-разработка", "веб-разработку", "веб-әзірлеу"),
    ("project management", "управление проектами", "управлению проектами", "жобаларды басқару"),
    ("wireframing","вайрфрейминг","каркасное проектирование","қаңқалық жобалау"),
    ("interface design","дизайн интерфейсов","интерфейс дизайны"),
    ("visual design","визуальный дизайн","визуалды дизайн"),
    ("information architecture","информационная архитектура","ақпараттық архитектура"),
    ("accessibility","доступность","қолжетімділік"),
    ("typography","типографика","типография"),
    ("color theory","colour theory","теория цвета","түс теориясы"),
    ("usability","удобство использования","қолдану ыңғайлылығы"),
    ("design thinking","дизайн-мышление","дизайн ойлау"),
    ("algorithms","алгоритмы","алгоритмдер"),
    ("data structures","структуры данных","деректер құрылымдары"),
    ("databases","базы данных","дерекқорлар"),
    ("database design","проектирование баз данных","дерекқорларды жобалау"),
    ("responsive design","адаптивный дизайн","бейімделгіш дизайн"),
    ("html",),("css",),("javascript",),("python",),
    ("version control","контроль версий","нұсқаларды басқару"),
    ("software testing","тестирование программного обеспечения","бағдарламалық жасақтаманы тестілеу"),
    ("risk management","управление рисками","тәуекелдерді басқару"),
    ("resource planning","планирование ресурсов","ресурстарды жоспарлау"),
    ("project planning","планирование проектов","жобаларды жоспарлау"),
    ("teamwork","командная работа","командалық жұмыс"),
)
# Even a lower-case, source-listed phrase can be a name, an imperative or
# a number written in words. Only release-reviewed qualitative concepts may
# enter the draft, never arbitrary source phrases.
_PLAIN = re.compile(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,5}",re.UNICODE)
_LOCATION_ONLY = {v.QuoteDetail.ABSENT, v.QuoteDetail.AMBIGUOUS}


def _safe_input(s):
    return (normalize("NFKC",s)==s and v._safe_quote_for_text(s) and not v.known_prompt_directive(s)
            and all(c.isprintable() for c in s))


def _noncurrent_scope(text):
    # Normalize only for an explicit scope veto, including split labels.
    # Nothing from this projection enters an answer or citation.
    key=" ".join(v._FOCUSED_HEADING_FORMAT.sub("",normalize("NFKC",text)).split())
    return bool(_NON_CURRENT_TOPIC.search(key))


def _glossary(source):
    # A word in a manifest is not a course-level fact. Require one explicit
    # positive topic list in the initial, consecutively identified front
    # matter. An unknown heading ends it; later lists cannot reopen it.
    boundary = v.local_course_overview_scope_end(source)
    if boundary is None or _noncurrent_scope(source.full_text):
        return set()
    canonical = {word: group for group in _GLOSSARY for word in group}
    allowed=set(); rooted=False; prefix=True
    for index,span in enumerate(source.spans):
        for match in re.finditer(r"[^\r\n]+", span.excerpt):
            raw=match[0]; line=raw.strip()
            if not line:continue
            offset=match.start()+len(raw)-len(raw.lstrip())
            key=" ".join(v._FOCUSED_HEADING_FORMAT.sub("",normalize("NFKC",line)).casefold().split())
            if topic:=_TOPIC.fullmatch(line):
                if (allowed or not rooted or not prefix or not _safe_input(raw)
                        or span.start+offset+len(line)>boundary
                        or source.full_text.find(line)!=span.start+offset
                        or source.full_text.find(line,span.start+offset+1)!=-1):
                    return set()
                # Verify the original line and its neighboring scope before
                # granting even the closed vocabulary; no subsections or
                # ambiguous orphaned table cells become the course overview.
                if not v._focused_neighbors_clear(source,index,offset,offset+len(line)):
                    return set()
                terms=_SEP.split(topic[1].removesuffix("."))
                if not 1<=len(terms)<=7 or any(term.casefold() not in canonical for term in terms):
                    return set()
                for term in terms:allowed.update(canonical[term.casefold()])
                continue
            if allowed:
                continue
            title=v._LOCAL_OVERVIEW_TITLE.fullmatch(line)
            root=bool(v._LOCAL_SYLLABUS_ROOT.fullmatch(line) or (title and title["title"])
                      or v._LOCAL_OVERVIEW_COURSE_CODE.fullmatch(line)
                      or v._LOCAL_OVERVIEW_HEADING.fullmatch(line))
            if (not root or not _safe_input(raw) or not v.local_course_overview_scope_quote_safe(line)
                    or v._flags(key)&{"negated","exception","mandatory","optional"}):
                prefix=False
            elif prefix:
                rooted=True
    return allowed


def _draft(texts, source, question, locale):
    if not any(_LEADS[locale].match(t.strip()) for t in texts):
        return None
    intent=natural_intent(question)
    if (intent.blocked or intent.unknown or not intent.fields or not set(intent.fields)<= {"overview","topics","objective"}
            or v.explicit_translation_locale(question) is not None):
        return None
    allowed=_glossary(source)
    if not allowed:
        return None
    kept={}; rows=0
    for text in texts:
        if rows>=4 or len(text)>260 or not _safe_input(text):
            continue
        line=text.strip().removesuffix(".")
        # Ensure separator after the introducing verb (for KK the reviewed
        # form has its predicate at the end).
        match=_LEADS[locale].match(line)
        if not match or (locale!="kk" and line[match.end():match.end()+1]!=" "):
            continue
        terms=line[match.end():].strip()
        if locale=="kk":
            end=_END_KK.search(terms)
            if not end:continue
            terms=terms[:end.start()]
        phrases=_SEP.split(terms)
        if not 1<=len(phrases)<=7 or any(not _PLAIN.fullmatch(p) or p.casefold() not in allowed for p in phrases):
            continue
        rows+=1
        for term in phrases:
            # Preserve only closed labels, never the vendor's affirmative
            # predicate or prose. A mentioned term is not course coverage.
            kept.setdefault(term.casefold(),None)
    if not kept:return None
    return v.ValidatedAnswer("unverified", "insufficient",
                             WARNING[locale]+"\n"+DRAFT_TERMS[locale]+" "+", ".join(kept)+".", (),
                             v.AnswerRejection.QUOTE)


def _local_proof(source, question, locale):
    # Only already reviewed, closed local intents. A vendor's lead-in and
    # terminology cannot affect which original evidence the student sees.
    intent=natural_intent(question)
    if (intent.blocked or intent.unknown or not intent.fields
            or not set(intent.fields)<={"overview","topics","objective","grading","deadlines"}):
        return None
    scope=v.local_course_overview_scope_end(source)
    if scope is None or _noncurrent_scope(source.full_text[:scope]):
        # Even an explicit description label can refer to example or prior
        # coursework. Do not present its otherwise literal quote as a local
        # answer about the selected course on this exceptional route.
        return None
    from .full_local_natural import full_local_natural

    # The classifier and all evidence here are independent of the model's
    # claims and quotes. The caller already pins the selected syllabus;
    # don't guess a course title to make a broader request eligible.
    local=full_local_natural(source,question=question,locale=locale,
                             document_id=source.document_id,course_title="")
    if (type(local) is not v.ValidatedAnswer or local.kind!="grounded"
            or local.status!="partial" or not local.citations or local.withheld is not None):
        return None
    ends={span.chunk_id:span.start for span in source.spans}
    if any(cite.chunk_id not in ends or ends[cite.chunk_id]+cite.quote_end>scope for cite in local.citations):
        return None
    text=LOCAL[locale]+"\n"+local.text
    if len(text)>12_000:return None
    return replace(local,text=text,withheld=v.AnswerRejection.QUOTE)


def recover(content, source, *, question, locale, rejected, validation_question=None):
    """Exact, server-pinned compact CF only; called after ordinary validation failed."""
    if (locale not in WARNING or source.coverage!="manifest_verified"
            or rejected.reason is not v.AnswerRejection.QUOTE or rejected.quote_detail not in _LOCATION_ONLY
            or source_conflict(source) or not _safe_input(question)):
        return None
    # Strict wire shape, no combination with overflow/incomplete schema
    # recovery. Parse the whole bounded result independently of the first
    # failed quote. Model status/note/reasoning never become a draft.
    answer=v._decode(content)
    if (answer.status not in ("grounded","partial") or not answer.claims
            or (answer.note.strip() and not _safe_input(answer.note))):
        return None
    starts=[s.start for s in source.spans]
    layout=v._CompactLayout(source.full_text)
    seen=set(); survivors=[]; discarded=[]
    for item in answer.claims:
        text=item.text.strip(); key=v._key(text)
        if (not _safe_input(item.text) or key in seen or len(set(item.quotes))!=len(item.quotes)):
            return None
        seen.add(key)
        missed=False; found=set(); exact_quotes=[]; ranges={}
        for quote in item.quotes:
            if not _safe_input(quote):return None
            try:
                located=v._locate(quote,source,starts,layout=layout)
            except v._LocationFailure as exc:
                if exc.detail not in _LOCATION_ONLY:return None
                missed=True;continue
            if located.text in found:return None
            found.add(located.text)
            exact_quotes.append(located.text)
            for idx,a,b in located.ranges:
                lo,hi=ranges.get(idx,(a,b));ranges[idx]=(min(a,lo),max(b,hi))
        if any(not v._safe_quote_for_text(source.spans[idx].excerpt[a:b]) for idx,(a,b) in ranges.items()):
            return None
        if missed:
            discarded.append(item)
        else:
            # `_locate` has already restored and checked exact source text.
            # Feed that text, in the original order, to the strict grouped
            # pass. Reusing the model spelling would lose a verified quote
            # because the second pass intentionally disables layout repair.
            survivors.append({"text": item.text, "quotes": exact_quotes})
    if not discarded:return None
    all_text=[x.text.strip() for x in answer.claims]
    # A discarded row must not hide a competing value, obligation or
    # explicit negation in the model output or source.
    clauses=[c for t in all_text for c in v._clauses(t)]
    if len(clauses)>48 or v._conflicts(clauses):return None
    flags=[v._flags(c) for c in clauses]
    if any(f & {"negated","mandatory","optional","exception"} for f in flags):return None
    v._require_conflicts("partial",all_text,source)
    if not survivors:
        return (_local_proof(source,question,locale)
                or _draft([c.text for c in discarded],source,question,locale))
    # Keep ONLY independently revalidated normal claims. The grouped strict
    # pass reruns source applicability, numbers, dates, merged ranges and
    # inter-claim contradiction checks. Never splice unverified prose into
    # a grounded history row, or manufacture a citation for a dropped item.
    filtered=json.dumps({"status":"partial","claims":survivors,"note":""},ensure_ascii=False)
    try:
        original=v._validate(filtered,source,locale=locale,
                             question=question if validation_question is None else validation_question,delivery=False)
    except v._Unsupported:
        # A semantically unsupported survivor is not evidence. Local proof
        # can still answer; a malformed/unsafe quote or conflict cannot.
        return _local_proof(source,question,locale)
    if original.withheld or original.status!="partial" or not original.citations:
        return _local_proof(source,question,locale)
    text=original.text.removesuffix(v._NOTES[locale]["partial"]).rstrip()+"\n"+PARTIAL[locale]
    if len(text)>12000:return None
    return replace(original,text=text,withheld=v.AnswerRejection.QUOTE)
