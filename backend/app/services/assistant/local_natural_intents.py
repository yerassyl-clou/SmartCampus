"""Conservative natural-question recognition for verified local selected-source evidence.

Not a provider classifier or arbitrary egress authorization. Whole independent
clauses match compositional grammar; recognized facts may answer a subset.
Unknown clauses stay unknown. A clearly foreign target/injection vetoes all
new local/broad routing. All published evidence is obtained separately.
"""
from dataclasses import dataclass
import re
from unicodedata import normalize

from .validate import known_prompt_directive, _safe_quote_for_text

# Optional conversational prefixes/suffixes, not a catalogue of exact phrases.
_PREFIX = re.compile(
    r"^(?:(?:hello|hi|hey|please|could you|can you|would you|tell me|"
    r"привет|здравствуй(?:те)?|добрый день|пожалуйста|подскажи(?:те)?|"
    r"скажи(?:те)?|можешь(?: ли)?|можете(?: ли)?|"
    r"сәлем(?:етсіз бе)?|өтінемін|айтып берші|айтыңызшы)\s*[,!:]?\s+)+",re.I)
_SPLIT = re.compile(r"[?!;\n]+|,\s*|\s+(?:and|also|и|а также|және|тағы)\s+(?="
    r"what\b|how\b|when\b|which\b|is\b|are\b|explain\s+(?:the\s+)?(?:grading|assessment)\b|the\s+(?:topics|grading|attendance)\b|"
    r"topics\b|grading\b|attendance\b|deadlines?\b|"
    r"что\b|как\b|каки[ехя]\b|сколько\b|когда\b|объясни(?:те)?\s+(?:критерии|систему|правила)\s+оцен\w*|тем[ыа]\b|"
    r"разбалл?овк|оцениван|посещаемост|дедлайн|"
    r"қандай\b|қалай\b|қанша\b|қашан\b|тақырып|бағалау|қатысу)",re.I)
_FOREIGN = re.compile(
    r"\b(?:another|other|different|foreign|unrelated|prerequisite|sample|obsolete)\s+"
    r"(?:course|subject|module|discipline|syllabus|document|class)\b|"
    r"\b(?:друг\w*|ин\w*|смежн\w*|предшествующ\w*|чуж\w*|устаревш\w*)\s+"
    r"(?:курс\w*|дисциплин\w*|предмет\w*|силлабус\w*|документ\w*)\b|"
    r"\b(?:басқа|өзге|бөлек|алдыңғы|ескі)\s+(?:пән\w*|курс\w*|силлабус\w*|құжат\w*)\b",re.I)
_CODE = re.compile(r"(?<!\w)[A-Z]{2,8}\s+\d{2,5}[A-Z]?(?!\w)")
_COURSE = r"(?:(?:this|the|our|current|selected)\s+)?(?:course|subject|class|module|syllabus)"
_COURSE_RU = r"(?:(?:этот|этого|этом|этой|эту|эта|данный|данного|данном|данной|текущий|текущего)\s+)?(?:курс\w*|предмет\w*|дисциплин\w*|силлабус\w*)"
_COURSE_KK = r"(?:(?:осы|бұл|берілген|таңдалған)\s+)?(?:пән\w*|курс\w*|силлабус\w*)"

def _rx(*parts):
    return re.compile("(?:"+"|".join(parts)+")",re.I)

# Conversational high-level requests can be answered with a directly
# evidenced description/objective. This does not identify another course,
# infer usefulness, or promise a complete synopsis of every syllabus field.
# Compose/explicit field-specific requests still retain their own stronger
# completeness requirements; unknown extra clauses prevent this shortcut.
_BRIEF_OVERVIEW = _rx(
    rf"(?:чем\s+(?:(?:мне|нам)\s+)?{_COURSE_RU}\s+(?:будет\s+)?полез(?:ен|на)|чем\s+(?:(?:мне|нам)\s+)?полез(?:ен|на)\s+{_COURSE_RU})",
    rf"(?:зачем|для чего)\s+(?:(?:мне|нам)\s+)?(?:нужно\s+|стоит\s+)?(?:изучать|учить|проходить)\s+{_COURSE_RU}",
    rf"(?:why\s+should\s+(?:we|i)\s+(?:take|study)|how\s+useful\s+is)\s+{_COURSE}",
    rf"что\s+(?:я буду|мы будем|студенты будут)\s+(?:изучать|проходить|осваивать)(?:\s+(?:на|в)\s+{_COURSE_RU})?",
    rf"какие\s+(?:практические\s+)?навыки\s+(?:я|мы)\s+(?:получу|получим|приобрету|приобретем|освою|освоим)(?:\s+(?:на|в)\s+{_COURSE_RU})?",
    rf"(?:объясни(?:те)?|опиши(?:те)?)\s+(?:мне\s+)?{_COURSE_RU}\s+(?:простыми|своими)\s+словами",
    rf"(?:about\s+(?:the\s+content\s+of\s+)?{_COURSE}|(?:briefly\s+)?(?:tell|describe|explain)\s+(?:me\s+)?(?:briefly\s+)?(?:about\s+)?{_COURSE})",
    rf"what\s+(?:useful|practical|new)\s+(?:things?|skills?|knowledge)\s+(?:will|can|do)\s+(?:i|we|students)\s+(?:learn|study|cover|gain|develop)(?:\s+in\s+{_COURSE})?",
    rf"(?:(?:кратко|вкратце|коротко)\s+)?(?:расскажи(?:те)?|опиши(?:те)?|объясни(?:те)?)\s+(?:мне\s+)?(?:(?:кратко|вкратце|коротко|немного)\s+)?(?:о|об|про)\s+(?:содержани\w*\s+)?{_COURSE_RU}(?:\s+(?:(?:кратко|вкратце|коротко)|простыми словами))?",
    rf"что\s+(?:полезного|нового|интересного|практического)\s+(?:(?:мы|я|студенты)\s+)?(?:будем\s+|буду\s+|будут\s+)?(?:проходи\w*|изуча\w*|осваива\w*|узна\w*)(?:\s+(?:на|в)\s+{_COURSE_RU})?",
    rf"что\s+(?:проходит|охватывает|изучает)\s+{_COURSE_RU}",
    rf"чему\s+(?:(?:мы|я|студенты)\s+)?(?:научим\w*|научусь|научат\w*)(?:\s+(?:на|в)\s+{_COURSE_RU})?",
    rf"(?:осы|бұл)\s+(?:пәнде|курста)\s+(?:қандай\s+пайдалы\s+(?:нәрселерді|дағдыларды)\s+(?:үйренеміз|меңгереміз)|не\s+үйренеміз)",
)

_FIELDS = {
 "overview": _rx(
     rf"about\s+(?:(?:the\s+)?content\s+of\s+)?{_COURSE}",
     rf"what(?:'s| is| will be)\s+(?:{_COURSE}|it)\s+(?:all\s+)?about",
     rf"what\s+(?:do|will|can)\s+(?:i|we|students)\s+(?:learn|study|cover)(?:\s+in\s+{_COURSE})?",
     rf"(?:(?:give|show|write|provide)\s+(?:me\s+)?(?:a\s+)?(?:short|quick|brief|concise)\s+(?:summary|overview|rundown)(?:\s+of)?|(?:briefly\s+)?(?:summari[sz]e|describe|outline|explain)|(?:a\s+)?(?:brief\s+)?(?:summary|overview)\s+of)\s+{_COURSE}(?:\s+(?:briefly|in simple words|in plain language))?",
     rf"(?:о чем\s+{_COURSE_RU}|что\s+(?:мы|студенты)\s+(?:будем\s+)?изуча\w*(?:\s+на\s+{_COURSE_RU})?|что\s+проход\w*\s+{_COURSE_RU})",
     rf"(?:(?:кратко\s+)?(?:расскажи(?:те)?|опиши(?:те)?|изложи(?:те)?|объясни(?:те)?)\s+(?:кратко\s+)?(?:о\s+)?(?:содержани\w*\s+)?|(?:сделай(?:те)?|дай(?:те)?|составь(?:те)?)\s+(?:кратк\w*\s+)?(?:обзор|резюме|содержание)\s+|(?:кратк\w*\s+)?(?:обзор|содержание|описание)\s+){_COURSE_RU}(?:\s+кратко)?",
     rf"(?:(?:қысқаша\s+)?(?:осы\s+)?силлабусты\s+(?:қысқаша\s+)?(?:сипатта(?:ңыз)?|түсіндір(?:іңіз)?)|{_COURSE_KK}\s+не\s+туралы|{_COURSE_KK}\s+туралы\s+(?:қысқаша\s+)?(?:айтып бер(?:ші)?|түсіндір(?:іңіз)?|сипатта(?:ңыз)?)|(?:қысқаша\s+)?{_COURSE_KK}\s+(?:мазмұнын|құрылымын)\s+(?:түсіндір(?:іңіз)?|сипатта(?:ңыз)?|айт(?:ып бер)?))",
 ),
 "topics": _rx(
     rf"what\s+(?:are\s+)?(?:the\s+)?(?:main\s+)?topics(?:\s+(?:will\s+(?:we|i)\s+(?:study|cover|learn)|are\s+(?:covered|studied|taught)))?(?:\s+in\s+{_COURSE})?",
     rf"(?:(?:list|show|give me)\s+(?:the\s+)?)?(?:main\s+)?(?:topics|course topics)(?:\s+(?:in|of)\s+{_COURSE})?",
     rf"(?:какие\s+(?:основные\s+)?темы(?:\s+(?:будем изучать|будут(?:\s+на\s+лекциях)?|изуча\w*|проход\w*|рассматрива\w*|разбира\w*))?(?:\s+(?:на|в)\s+{_COURSE_RU}|\s+{_COURSE_RU})?|(?:список\s+|основные\s+)?тем[ыа](?:\s+{_COURSE_RU})?)",
     rf"(?:{_COURSE_KK}\s+қандай\s+(?:негізгі\s+)?тақырыптар(?:\s+(?:оқытылады|қарастырылады|қаралады|өтеміз|бар))?|қандай\s+тақырыптар(?:\s+(?:оқытылады|қарастырылады|қаралады|өтеміз))?|(?:негізгі\s+)?тақырыптар(?:\s+тізімі)?)",
 ),
 "assignments": _rx(
     rf"(?:what\s+(?:are\s+)?(?:the\s+)?(?:course\s+)?(?:assignments|tasks|coursework)(?:\s+(?:are\s+there|are\s+(?:planned|required)|will\s+(?:we|i)\s+(?:do|complete)))?|(?:which|what)\s+(?:assignments|tasks)\s+(?:should|must|will)\s+(?:we|i)\s+(?:do|complete))(?:\s+(?:in|for)\s+{_COURSE})?",
     rf"(?:какие\s+(?:учебные\s+|основные\s+)?(?:задания|работы)(?:\s+(?:предусмотрен\w*|будут|(?:мне\s+|нам\s+)?(?:нужно|надо|необходимо)\s+(?:выполнить|сдать)|мы\s+будем\s+выполнять))?)(?:\s+(?:по|на|в)\s+{_COURSE_RU})?",
     rf"(?:қандай\s+(?:оқу\s+)?тапсырмалар\s+(?:бар|беріледі|орындаймыз)|{_COURSE_KK}\s+қандай\s+тапсырмалар\s+бар)",
 ),
 "attendance": _rx(
     rf"(?:what\s+(?:are|is)\s+(?:the\s+)?(?:attendance\s+(?:rules|policy|requirements)|rules\s+for\s+attendance)|(?:attendance\s+(?:rules|policy|requirements)|attendance)|how many\s+(?:classes|lessons|lectures)\s+(?:can|may)\s+(?:i|we)\s+miss|what\s+happens\s+if\s+(?:i|we)\s+(?:miss|skip)\s+(?:a\s+)?(?:class|classes|lectures)|(?:do|must)\s+(?:i|we)\s+(?:have to\s+)?attend\s+(?:all\s+)?(?:classes|lectures)|(?:are there|do we get)\s+points\s+for\s+attendance)(?:\s+in\s+{_COURSE})?",
     rf"(?:какие\s+(?:правила|требования)\s+(?:посещаемости|посещения|по посещению)|(?:какая\s+|правила\s+)?посещаемост\w*|сколько\s+(?:пар|занятий|лекций)\s+(?:можно|разрешено)\s+пропустить|что\s+будет\s+если\s+(?:пропустить|не посещать)\s+(?:занятия|пары|лекции)|(?:обязательно ли|нужно ли)\s+(?:ходить на|посещать)\s+(?:занятия|лекции|пары)|(?:есть ли|дают ли|начисляют ли)\s+баллы\s+за\s+посещаемость)(?:\s+(?:на|в)\s+{_COURSE_RU})?",
     r"(?:қатысу(?:\s+ережелері|\s+талаптары)?(?:\s+қандай)?|қанша\s+сабақ\s+(?:жіберуге|қалдыруға)\s+болады|сабаққа\s+қатысу\s+(?:міндетті ме|ережелері қандай)|қатысу\s+үшін\s+балл\s+бар ма)",
 ),
 "grading": _rx(
     r"explain\s+(?:the\s+)?(?:grading|assessment)\s+(?:criteria|system|weights)(?:\s+in\s+(?:plain|simple)\s+(?:words|language|terms))?",
     rf"из чего\s+(?:складывается|состоит|формируется)\s+(?:(?:итоговая|общая|финальная)\s+)?(?:оценка|сумма баллов)(?:\s+по\s+{_COURSE_RU})?",
     r"сколько\s+(?:процентов|%)\s+(?:занимает|составляет|весит|дает)\s+(?:(?:финальный|итоговый)\s+)?экзамен",
     r"объясни(?:те)?\s+(?:критерии|систему|правила)\s+оценивани\w*",
     r"бағалау\s+критерийлерін\s+түсіндір(?:іңіз)?",
     rf"(?:how\s+(?:is|are|do)\s+(?:(?:the|this|my|our|final|overall|course)\s+)*(?:grade|grades|points|score|course|assessment)\s+(?:calculated|distributed|graded|determined|assessed|counted)|(?:how\s+(?:is|are)\s+)?(?:this|the)\s+course\s+(?:graded|assessed)|what(?:'s| is| are)\s+(?:the\s+)?(?:grading|assessment|grade|points)\s+(?:breakdown|criteria|system|weights)|(?:grading|grade|assessment)\s*(?:breakdown|system|criteria|weights)?|how\s+to\s+(?:get|earn)\s+(?:the\s+)?(?:maximum|full)\s+(?:points|score|grade))(?:\s+(?:in|for)\s+{_COURSE})?",
     rf"(?:как\s+(?:расс?читыва\w*|выставля\w*|счита\w*|формиру\w*|складыва\w*)\s+(?:итогов\w*\s+|финальн\w*\s+|общ\w*\s+)?(?:балл\w*|оценк\w*|результат\w*)|как\s+(?:распределя\w*|начисля\w*)\s+балл\w*|как\s+оценива\w*\s+{_COURSE_RU}|(?:какая\s+(?:(?:тут|здесь)\s+)?)?(?:разбалл?овка|оценивани\w*|распределение баллов|система оценивания)(?:\s+по\s+{_COURSE_RU})?|что\s+мне\s+нужно\s+сделать\s+чтобы\s+получить\s+максимальн\w*\s+балл\w*|как\s+(?:набрать|получить)\s+максимальн\w*\s+балл\w*)(?:\s+по\s+{_COURSE_RU})?",
     rf"(?:{_COURSE_KK}\s+қалай\s+бағаланады|{_COURSE_KK}\s+бағалау\s+жүйесі(?:н)?(?:\s+(?:түсіндір(?:іңіз)?|қандай))?|балл\w*\s+қалай\s+(?:есептеледі|бөлінеді)|бағалау(?:\s+жүйесі)?)",
 ),
 "deadlines":_rx(
     rf"(?:what\s+(?:are|is)\s+(?:the\s+)?(?:main\s+|important\s+|submission\s+)?deadlines?|(?:main\s+)?deadlines?)(?:\s+(?:for|in)\s+{_COURSE})?",
     rf"(?:(?:какие|когда)\s+(?:основные\s+|важные\s+)?(?:дедлайн\w*|сроки\s+сдачи)(?:\s+есть)?|(?:важные\s+)?дедлайн\w*)(?:\s+(?:по|в)\s+{_COURSE_RU})?",
     r"(?:қандай\s+(?:негізгі\s+)?мерзімдер|тапсыру\s+мерзімдері\s+қандай|тапсыру\s+мерзімдері)",
 ),
 "midterm":_rx(r"(?:when\s+is\s+the\s+midterm|which\s+week\s+is\s+the\s+midterm|when\s+will\s+(?:we have|be)\s+(?:the\s+)?midterm)",
               r"(?:когда\s+(?:будет\s+)?мидтерм|на\s+какой\s+неделе\s+(?:будет\s+)?мидтерм)",
               r"(?:мидтерм\s+қай\s+аптада\s+(?:болады|өтеді)|мидтерм\s+қашан)"),
}
_WEEK = (
    re.compile(r"(?:what(?:'s| is| are)\s+(?:the\s+)?(?:topic\w*|covered|planned)\s+(?:for|in|on)\s+week\s+(?P<n>\d{1,2})|what\s+(?:will|do)\s+(?:we|i)\s+(?:study|learn|cover)\s+(?:in|on)\s+week\s+(?P<m>\d{1,2})|week\s+(?P<k>\d{1,2})\s+topics?)",re.I),
    re.compile(r"(?:(?:что\s+(?:будет|изучаем|проходим)|какие\s+темы)\s+на\s+(?P<n>\d{1,2})(?:[- ]?(?:й|ой))?\s+недел\w*|тем[аы]\s+(?:недели\s+(?P<m>\d{1,2})|(?P<k>\d{1,2})(?:[- ]?й)?\s+недели))",re.I),
    re.compile(r"(?:(?P<n>\d{1,2})[- ]?апта(?:да|ның)\s+(?:қандай\s+тақырып(?:тар)?(?:\s+(?:оқытылады|қарастырылады|қаралады))?|тақырыбы\s+қандай|не\s+өтеміз))",re.I),
)


@dataclass(frozen=True, slots=True)
class NaturalIntent:
    fields: tuple[str,...]
    unknown: bool=False
    blocked: bool=False
    brief_overview: bool=False


def _normalize(clause):
    value=" ".join(normalize("NFKC",clause).casefold().replace("ё","е").split())
    return _PREFIX.sub("",value).strip(" .,:?!").strip()


def natural_intent(question,course_title=""):
    if (type(question) is not str or not 0<len(question)<=600
            or known_prompt_directive(question) or not _safe_quote_for_text(question)
            or _FOREIGN.search(normalize("NFKC",question))):
        return NaturalIntent((),blocked=True)
    # Reject an explicit other course code or named generic-course target;
    # the selected owned document is the only source, never a substitution.
    if any(not re.search(r"(?<!\w)"+re.escape(code.group())+r"(?!\w)",course_title,re.I) for code in _CODE.finditer(question)):
        return NaturalIntent((),blocked=True)
    from ..course_overview import overview_target, _matches
    # Preserve common punctuation within "что нужно сделать, чтобы..." etc.
    parts=_SPLIT.split(re.sub(r",\s+(?=чтобы\b|to\b)"," ",question,flags=re.I))
    fields=[]; unknown=False; brief=False
    named_compound=re.compile(r"^(?i:расскажи(?:те)?\s+(?:о|про)|tell me about)\s+"
                              r"(?P<name>[A-ZА-ЯЁ][\w-]+(?:\s+[A-ZА-ЯЁ][\w-]+){1,5})$")
    for raw in parts:
        clause=_normalize(raw)
        if not clause or clause in {"привет","здравствуйте","здравствуй","добрый день","hello","hi","hey","сәлем","сәлеметсіз бе","пожалуйста","please"}:
            continue
        week=next((match for rule in _WEEK if (match:=rule.fullmatch(clause))),None)
        if week:
            n=int(next(v for v in week.groups() if v is not None))
            if 1<=n<=52:
                fields.append(f"week:{n}")
            else:
                unknown=True
            continue
        if _BRIEF_OVERVIEW.fullmatch(clause):
            fields.append("overview")
            brief=True
            continue
        selected=[field for field,pattern in _FIELDS.items() if pattern.fullmatch(clause)]
        if len(selected)==1:
            fields.extend(selected)
        else:
            # Retain the separately reviewed P0 exact local focus forms
            # inside a varied message. This does not grant provider scope.
            from .local_focus import focused_kind
            exact=next((kind for lang in ("en","ru","kk")
                        if (kind:=focused_kind(raw.strip(),lang)) is not None),None)
            if exact:
                fields.append(exact)
                continue
            raw_clause=raw.strip(" .?!")
            target=overview_target(raw_clause)
            if target and not _matches(target,course_title):
                return NaturalIntent((),blocked=True)
            # A named multiword target followed by an independent ambiguous
            # grade/attendance etc clause is not permission to substitute the
            # selected course. Single free academic topic prose can still
            # enter existing CF-only route.
            named=named_compound.fullmatch(raw_clause)
            if len(parts)>1 and named and not _matches(named["name"],course_title):
                return NaturalIntent((),blocked=True)
            unknown=True
    fields=list(dict.fromkeys(fields))
    if len(fields)>6:
        unknown=True
        fields=fields[:6]
    return NaturalIntent(tuple(fields),unknown,brief_overview=brief and not unknown and fields==["overview"])
