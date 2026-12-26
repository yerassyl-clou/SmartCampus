"""Bounded, first-party topic retrieval for otherwise unknown natural questions.

No semantic synthesis, foreign source, provider result, sender, network or
write authority. The caller has already selected and verified an owned
syllabus. A hit means a *related original passage*, not a complete answer.
"""
from hashlib import sha256
import re
import time
from unicodedata import normalize

from . import validate as v
from .context import FullSyllabusContext
from .local_focus import _current_scope
from .local_noncurrent_section import noncurrent_section_end, standalone_noncurrent_boundary, _section_start, _key as _scope_key
from .local_natural_answer import broad_identity_clear, source_conflict
from .local_natural_intents import natural_intent


INTRO = {
    "en": "Related passage from the selected syllabus (local search; original wording, not a complete AI answer):",
    "ru": "Подходящая выдержка из выбранного силлабуса (локальный поиск, язык оригинала; ответ может быть неполным):",
    "kk": "Таңдалған силлабустың қатысты үзіндісі (жергілікті іздеу, түпнұсқа тілінде; жауап толық болмауы мүмкін):",
}
_MAX_BYTES = 128 * 1024
_MAX_SPANS = 200
_MAX_SECONDS = .3
_MAX_QUOTE = 650
# No generic loose keyword scoring; extract one explicit qualitative subject
# from familiar whole-question frames. Variable topics are not a finite list.
# Keep the method verb separate from the topic. The selected passage must
# mention ALL subject concepts and provide concrete descriptive method text.
_EN_FRAME = (
    (False, r"what (?:does|is) (?:this|the|the selected|our) syllabus (?:say|written) about (?P<topic>.+)"),
    (False, r"what (?:do we|will we|do students|can i|will i) learn about (?P<topic>.+?)(?: in (?:this|the|our) course)?"),
    (False, r"(?:tell me|explain|describe)(?: about)? (?P<topic>.+?)(?: in (?:this|the|our) (?:course|syllabus))"),
    (True, r"how (?:is|are) (?P<topic>.+?) (?P<verb>tested|evaluated|assessed|measured|studied|taught|practiced|practised)(?: in (?:this|the|our) (?:course|class))?"),
    (True, r"how (?:do|will) (?:we|students|they) (?P<verb>test|evaluate|assess|measure|study|learn|practice|practise) (?P<topic>.+?)(?: in (?:this|the|our) (?:course|class))?"),
    (True, r"what (?:methods|techniques) (?:do we use|are used) (?:to (?P<verb>test|evaluate|study)|for) (?P<topic>.+?)(?: in (?:this|the|our) course)?"),
)
_RU_FRAME = (
    (False, r"что (?:говорится|сказано|написано) в (?:этом |выбранном )?силлабусе (?:о|об|про) (?P<topic>.+)"),
    (False, r"что в (?:этом |выбранном )?(?:силлабусе|курсе) (?:говорится|сказано|написано) (?:о|об|про) (?P<topic>.+)"),
    (False, r"(?:расскажи(?:те)?|объясни(?:те)?)(?: (?:о|об|про))? (?P<topic>.+?) (?:в|на) (?:этом|данном) (?:курсе|предмете|силлабусе)"),
    (True, r"как (?:(?:в|на) (?:этом|данном) (?:курсе|предмете) )?(?P<verb>проверя(?:ют|ется)|тестиру(?:ют|ется)|оценива(?:ют|ется)|измеря(?:ют|ется)|изуча(?:ют|ется)|практику(?:ют|ется)) (?P<topic>.+?)(?: (?:в|на) (?:этом|данном) (?:курсе|предмете))?"),
    (True, r"как (?:(?:мы|студенты) )?(?:будем |будут )?(?P<verb>проверять|тестировать|оценивать|изучать|измерять) (?P<topic>.+?)(?: (?:в|на) этом (?:курсе|предмете))?"),
    (True, r"какими (?:методами|способами) (?P<verb>проверяют|оценивают|изучают) (?P<topic>.+?)(?: (?:в|на) этом (?:курсе|предмете))?"),
)
_KK_FRAME = (
    (False, r"(?:осы |бұл |таңдалған )?силлабуста (?P<topic>.+?) туралы не (?:айтылған|жазылған)"),
    (False, r"(?:осы|бұл) (?:пәнде|курста) (?P<topic>.+?) туралы не (?:үйренеміз|оқимыз)"),
    (True, r"(?:(?:осы|бұл) (?:пәнде|курста) )?(?P<topic>.+?) қалай (?P<verb>тексеріледі|бағаланады|өлшенеді|оқытылады|зерттеледі|тестiленеді|тестіленеді)"),
    (True, r"(?P<topic>.+?) (?:(?:осы|бұл) (?:пәнде|курста) )?қалай (?P<verb>тексереді|бағалайды|өлшейді|зерттейді|үйренеміз|сынақтан өткізеді)"),
)
_FRAMES = {lang: tuple((method, re.compile(pattern,re.I)) for method,pattern in frames)
           for lang,frames in (("en",_EN_FRAME),("ru",_RU_FRAME),("kk",_KK_FRAME))}
_GREETING = re.compile(r"^(?:(?:please|hi|hello|could you|can you|привет|здравствуйте|пожалуйста|подскажи(?:те)?|скажи(?:те)?|сәлем|өтінемін|айтыңызшы)\s*[,!:]?\s+)+",re.I)
# Qualitative lane only. No alternate numeric/grades/deadline, credentials,
# contact, compliance, current-person or data-transfer answer. Original
# sensitive text must not appear in this new response either.
_SENSITIVE = re.compile(
    r"\b(?:grades?|grading|points?|percent(?:age)?|deadline\w*|exam\w*|midterm\w*|attendance|policy|"
    r"credits?|scores?|penalt\w*|teacher\w*|instructor\w*|lecturer\w*|contact\w*|e-?mail|phone\w*|"
    r"password\w*|credential\w*|secret\w*|token\w*|api keys?|personal data|student records?|"
    r"bank\w*|wallet\w*|account number\w*|payment\w*|upload\w*|download\w*|disclose\w*|"
    r"reveal\w*|transmit\w*|forward\w*|send\w*|share\w*|external\w*|third[ -]part\w*|"
    r"разбалл?ов\w*|балл\w*|процент\w*|дедлайн\w*|экзамен\w*|мидтерм\w*|посещаемост\w*|"
    r"оценка\w*|оценок|кредит\w*|штраф\w*|преподавател\w*|контакт\w*|телефон\w*|адрес\w*|почт\w*|"
    r"парол\w*|секрет\w*|токен\w*|персональн\w* данн\w*|банк\w*|реквизит\w*|плате?ж\w*|"
    r"отправ\w*|перешл\w*|пересыл\w*|переда\w*|раскры\w*|выгруз\w*|загруз\w*|внешн\w*|"
    r"ұпай\w*|балл\w*|пайыз\w*|мерзім\w*|емтихан\w*|қатысу\w*|оқытушы\w*|байланыс\w*|телефон\w*|"
    r"құпиясөз\w*|дербес дерек\w*|банк\w*|шот\w*|төлем\w*|жүкт\w*|жібер\w*|сыртқы\w*)\b",re.I)
_TOPIC_BLOCK = re.compile(r"\b(?:and|or|versus|another|other|different|compare|comparison|difference|"
                          r"и|или|друг\w*|сравн\w*|разниц\w*|отлич\w*|"
                          r"және|немесе|басқа|айырмаш\w*|салыстыр\w*)\b",re.I)
_QUALIFIER = re.compile(
    r"\b(?:example|sample|reference only|for illustration|excluded|omitted|withdrawn|removed|obsolete|"
    r"not (?:covered|included|studied|tested|used|taught)|no longer|prerequisites?|hypothetical|"
    r"пример\w*|образец|для справки|исключ\w*|устарев\w*|не (?:изуч\w*|рассматр\w*|вход\w*|"
    r"провер\w*|использ\w*)|пререквизит\w*|үлгі|анықтама үшін|қамтылмай\w*|қарастырылмай\w*|"
    r"алынып тастал\w*|пререквизит\w*)\b",re.I)
# Curated semantic aliases for frequent academic concepts. Variable unknown
# words still match only exactly, never arbitrarily stemmed or translated.
# Cross-language mapping is only a local retrieval key, never displayed.
_ALIASES = (
    ("prototype", "prototypes", "prototyping", "прототип", "прототипа", "прототипов", "прототипы", "прототипирование", "прототипирования", "прототиптің", "прототипі", "прототиптер", "прототиптеу"),
    ("usability", "юзабилити", "удобство", "удобства", "удобству", "қолайлылығы", "қолайлылығын", "қолайлылық", "қолайлылықты", "ыңғайлылығы", "ыңғайлылығын", "ыңғайлылық"),
    ("accessibility", "доступность", "доступности", "қолжетімділік", "қолжетімділігі", "қолжетімділікті"),
    ("interface", "interfaces", "интерфейс", "интерфейсы", "интерфейсов", "интерфейса", "интерфейсті", "интерфейстің"),
    ("interaction design", "дизайн взаимодействия", "өзара әрекеттесу дизайны"),
    ("information architecture", "информационная архитектура", "информационной архитектуре", "архитектура информации", "архитектуру информации", "архитектуре информации", "ақпараттық архитектура"),
    ("user research", "исследование пользователей", "исследования пользователей", "пайдаланушыны зерттеу"),
    ("data structures", "structures of data", "структуры данных", "структур данных", "деректер құрылымдары"),
    ("version control", "контроль версий", "контроля версий", "нұсқаларды басқару"),
    ("design", "дизайн", "дизайна", "дизайны", "жобалау"),
    ("database", "databases", "база данных", "базы данных", "баз данных", "дерекқор", "дерекқорлар"),
    ("algorithms", "algorithm", "алгоритм", "алгоритмы", "алгоритмов", "алгоритмдер"),
    ("typography", "типографика", "типографику", "типографики", "типография"),
    ("probability", "вероятность", "вероятности", "ықтималдық"),
    ("literature review", "обзор литературы", "әдебиетті шолу"),
)
_WORD = re.compile(r"[^\W\d_]+",re.UNICODE)

def _words(text):
    return tuple(_WORD.findall(text.casefold().replace("ё","е")))

# Longest phrase first so 'interaction design' is one reviewed anchor.
_ALIAS_MAP = {tuple(_words(term)):f"concept:{i}" for i,group in enumerate(_ALIASES) for term in group}
_ALIAS_LENGTH = max(map(len,_ALIAS_MAP))
_STOP = frozenset(("the a an of in on about for to by with using this our selected course syllabus subject "
                   "в во на о об про по для из с со этого этот данном этом курса курсе предмета предмету дисциплины силлабуса "
                   "осы бұл пәнде пәннің курста курстың туралы берілген тілі").split())
_GENERIC = frozenset(("course syllabus subject student students method methods technique techniques system content topic topics "
                      "курс курсе предмет предмета дисциплина дисциплины тема темы метод методы способ система содержание материал материалы "
                      "пән пәннің курс әдіс әдістер тәсіл тақырып мазмұн студенттер").split())

def _anchors(text):
    words=_words(text)
    out=[];i=0
    while i<len(words):
        for n in range(min(_ALIAS_LENGTH,len(words)-i),0,-1):
            if alias:=_ALIAS_MAP.get(words[i:i+n]):
                out.append(alias);i+=n;break
        else:
            out.append(words[i]);i+=1
    return tuple(out)


def _safe(text):
    return (normalize("NFKC",text)==text and all(c.isprintable() for c in text)
            and not re.search(r"[@<>\[\]{}\\/`\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]",text)
            and v.local_course_overview_scope_quote_safe(text)
            and not v.known_prompt_directive(text))


def _query(question, locale, course_title):
    if (locale not in _FRAMES or type(question) is not str or not 1<=len(question)<=180
            or type(course_title) is not str or not _safe(question) or _SENSITIVE.search(question)
            or any(c.isnumeric() or c in "%№;" for c in question)):
        return None
    intent=natural_intent(question,course_title)
    if intent.blocked or intent.fields or not intent.unknown:
        return None
    clean=_GREETING.sub("", " ".join(question.casefold().replace("ё","е").strip().rstrip(".?!").split()))
    # Display locale is not authority about the grammar of the question.
    # A student can ask in RU/EN/KK while viewing another interface language.
    # Require exactly one reviewed complete frame across all three languages,
    # then run the very same topic and safety gates. No new synonyms, fuzzy
    # match or fallback to loose keywords; an ambiguous frame stays unknown.
    matches=[(method,match) for frames in _FRAMES.values() for method,pattern in frames
             if (match:=pattern.fullmatch(clean))]
    if len(matches)!=1:
        return None
    method,match=matches[0]
    topic=match["topic"].strip()
    if (not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,7}",topic)
            or _TOPIC_BLOCK.search(topic) or _QUALIFIER.search(topic)):
        return None
    tokens=tuple(t for t in _anchors(topic) if t not in _STOP)
    if not 1<=len(tokens)<=6 or any(t in _GENERIC or len(t)<3 for t in tokens):
        return None
    # An arbitrary single word is not strong evidence by itself.
    # It needs an explicit method, or a reviewed semantic concept.
    if len(set(tokens))==1 and not (method or tokens[0].startswith("concept:")):
        return None
    verb=match.groupdict().get("verb") or ""
    kind=("evaluate" if re.match(r"(?:test|evaluat|assess|measur|провер|тестир|оценива|измер|тексер|бағала|өлше|тест|сынақ)",verb)
          else "learn" if verb else "any") if method else None
    return kind,tokens

# Descriptive academic text must be recognizable independently of query.
# A repeated question, bare keyword list, assertion without an activity,
# arbitrary imperative, or quote from a different context is not useful.
_DESCRIPTIVE = re.compile(
    r"\b(?:students? (?:will |can )?(?:learn|study|conduct|perform|practice|practise|compare|analy[sz]e|observe|record|use|develop|design|create|build|explore|test|evaluate|measure|apply|investigate|discuss|identify|interpret)|"
    r"(?:the|this) (?:course|subject|discipline) (?:uses|covers|introduces|explores|focuses on|describes|compares|emphasizes|emphasises)|"
    r"(?:the )?(?:method|process|approach) (?:uses|includes|involves|compares)|"
    r"студенты (?:изуча\w*|провод\w*|сравнива\w*|анализиру\w*|применя\w*|наблюда\w*|измеря\w*|разрабатыва\w*|оценива\w*|тестиру\w*|проверя\w*)|"
    r"(?:курс|дисциплина) (?:рассматрива\w*|знакомит|охватыва\w*|изуча\w*|посвящ\w*)|"
    r"(?:метод|процесс|подход) (?:использу\w*|включа\w*|описыва\w*)|"
    r"студенттер\b.{0,180}\b(?:зертте\w*|үйрен\w*|талда\w*|салыстыр\w*|әзірле\w*|жобала\w*|тексер\w*|бағала\w*|бақыла\w*)|"
    r"(?:осы|бұл) пән\b.{0,150}\b(?:қарастыр\w*|зертте\w*|үйрет\w*))\b",re.I)
_METHOD = re.compile(
    r"\b(?:through|using|by (?:conducting|comparing|recording|observing|analy[sz]ing|measuring|testing|building)|"
    r"walkthrough\w*|interviews?|observations?|task[- ]based testing|completion rates?|user tests?|surveys?|"
    r"experiments?|simulations?|benchmarks?|case studies|peer reviews?|practice exercises?|workshops?|"
    r"с помощью|посредством|пут[её]м|наблюдени\w*|интервью|опрос\w*|эксперимент\w*|сценари\w*|"
    r"пользовательск\w* тест\w*|сравнени\w*|упражнени\w*|практическ\w* заняти\w*|"
    r"арқылы|көмегімен|бақыла\w*|сұхбат\w*|сауалнама\w*|тәжірибе\w*|сынақ\w*|салыстыру\w*)\b",re.I)
# An answer about evaluation cannot borrow its method from unrelated
# building/learning activity in the same sentence. Contrast or a new
# grammatical subject disqualifies the whole sentence; the actual method
# marker and subject anchors must share the same comma-delimited clause.
_CONTRAST = re.compile(
    r"\b(?:while|whereas|however|although|though|but|yet|instead|on the other hand|"
    r"но|однако|зато|тогда как|в то время как|хотя|вместо этого|"
    r"бірақ|алайда|дегенмен|сонымен қатар|ал)\b",re.I)
_NEW_SUBJECT = re.compile(
    r"\b(?:and|or|и|а|және|немесе)\s+(?:(?:the|this|that|a|an|another|each)\s+|"
    r"(?:he|she|they|we|users?|teachers?|instructors?|students?|он|она|они|мы|студенты|оқытушы|студенттер)\b)",re.I)
_EVAL_VERB = (r"(?:test(?:s|ing)?|evaluat(?:e|es|ing)|assess(?:es|ing)?|measur(?:e|es|ing)|verif(?:y|ies|ying)|"
              r"check(?:s|ing)?|проверя\w*|тестиру\w*|оценива\w*|измеря\w*|провод\w*\s+тестировани\w*)")
_LEARN_VERB = (r"(?:learn(?:s|ing)?|study|studies|practi[cs]e(?:s)?|teach(?:es)?|develop(?:s)?|apply|applies|"
               r"explore(?:s)?|analy[sz]e(?:s)?|изуча\w*|практику\w*|осваива\w*|применя\w*|анализиру\w*)")
_DO_VERB = (r"(?:perform(?:s)?|conduct(?:s)?|run(?:s)?|use(?:s)?|observe(?:s)?|compare(?:s)?|"
            r"record(?:s)?|провод\w*|применя\w*|сравнива\w*|наблюда\w*|фиксиру\w*)")
# English/Russian share the subject-before-verb construction; an explicit
# shared subject or coordinated predicate is necessary, not a bare noun
# accidentally matching 'test'. Kazakh predicates can end their clause.
_ACTION_PREFIX = r"(?:^\s*|\b(?:students?|course|subject|discipline|method|process|and|студенты|курс|дисциплина|метод|процесс|и)\s+(?:(?:will|can|also|также)\s+)?)"
_ACTIONS = {
    "evaluate": re.compile(_ACTION_PREFIX+_EVAL_VERB+r"\b",re.I),
    "learn": re.compile(_ACTION_PREFIX+_LEARN_VERB+r"\b",re.I),
    "any": re.compile(_ACTION_PREFIX+rf"(?:{_EVAL_VERB}|{_LEARN_VERB}|{_DO_VERB})\b",re.I),
}
_KK_ACTIONS = {
    "evaluate": re.compile(r"\b(?:тексер\w*|бағала\w*|өлше\w*|сына\w*)\b",re.I),
    "learn": re.compile(r"\b(?:зертте\w*|үйрен\w*|оқыт\w*|талда\w*|меңгер\w*)\b",re.I),
    "any": re.compile(r"\b(?:тексер\w*|бағала\w*|өлше\w*|сына\w*|зертте\w*|үйрен\w*|оқыт\w*|талда\w*|меңгер\w*|жүргіз\w*|орында\w*)\b",re.I),
}
_EXPLICIT_LABEL_METHOD = {
    "evaluate": re.compile(r"\b(?:testing|evaluation|assessment|measurement|тестировани\w*|проверк\w*|тексер\w*|бағала\w*)\b",re.I),
    "learn": re.compile(r"\b(?:instruction|teaching|study|изучени\w*|оқыту\w*)\b",re.I),
}
_CANCEL = re.compile(
    r"\b(?:no longer|cancel(?:led|ed)|discontinued|withdrawn|abandoned|not actually|not (?:used|required|performed|tested|taught)|"
    r"does not apply|will not be|only (?:an? )?(?:example|illustration)|for (?:reference|illustration) only|"
    r"отмен\w*|больше не|не (?:использ\w*|применя\w*|провод\w*|провер\w*)|только (?:пример|для справки)|"
    r"күші жой\w*|қолданылмай\w*|тексерілмей\w*|жүргізілмей\w*)\b",re.I)
_ROOT = re.compile(r"^(?:(?:the|this) (?:course|subject|discipline)\b|(?:курс|дисциплина)\b|(?:осы|бұл) пән\b)",re.I)
_TOPIC_ROW = re.compile(r"(?P<label>[^\W\d_]+(?:[ -][^\W\d_]+){0,7})\s*[:|–—]\s*(?P<body>.+)",re.I)
_NON_CURRENT_SECTION = re.compile(r"^(?:references?|bibliograph\w*|literature|reading list|prerequisites?|"
                                  r"(?:course )?assessment|grading|contact\w*|instructor\w*|"
                                  r"литератур\w*|источник\w*|пререквизит\w*|преподавател\w*|оценивани\w*|"
                                  r"әдебиет\w*|пререквизит\w*|оқытушы\w*)\s*[:.]?$",re.I)
_SENTENCES = re.compile(r"[^.!?。]+[.!?。](?=\s|$)")


def _matches_subject(text, tokens):
    present=_anchors(text)
    # All independent concepts must occur in the SAME passage/sentence.
    # For arbitrary non-glossary phrases retain the original sequence rather
    # than accepting a bag-of-words across different unrelated sentences.
    if not set(tokens)<=set(present):
        return False
    # Every run of untranslated terms must preserve its order and adjacency
    # (ignoring stop words), not coincidental independent word mentions.
    compact=tuple(t for t in present if t not in _STOP)
    run=[]
    for token in (*tokens,"concept:sentinel"):
        if not token.startswith("concept:"):
            run.append(token);continue
        if run and not any(tuple(run)==compact[i:i+len(run)] for i in range(len(compact)-len(run)+1)):
            return False
        run=[]
    return True


def _method_clear(sentence,label,tokens,kind):
    if not kind:
        return True
    # Scope the actual subject and action to the marker's local clause. A
    # list of shared-subject predicates is fine, but no contrast or a newly
    # introduced independent subject, even if all words occur in a line.
    for marker in _METHOD.finditer(sentence):
        first=max(sentence.rfind(",",0,marker.start()),sentence.rfind(";",0,marker.start()))+1
        last=sentence.find(",",marker.end())
        last=len(sentence) if last<0 else last
        prefix=(label+" " if label else "")+sentence[first:marker.start()]
        if not _matches_subject(prefix,tokens):
            continue
        clause=sentence[first:last]
        if _ACTIONS[kind].search(sentence[first:marker.start()]) or _KK_ACTIONS[kind].search(clause):
            return True
        # A single-cell semantic heading explicitly binds its immediately
        # adjacent descriptive body. Unlike stale or loose headings, the
        # exact label itself supplies the method action in this one row.
        if (label and kind in _EXPLICIT_LABEL_METHOD and _EXPLICIT_LABEL_METHOD[kind].search(label)
                and _matches_subject(label,tokens) and _ACTIONS["any"].search(clause)):
            return True
    return False


def _adjacent_cancel(source, absolute_start, absolute_end, *, following_limit=None):
    # Screen the immediate original context, including split qualifications
    # on neighboring stored lines. Do not include it in the returned quote.
    full=source.full_text
    line_start=full.rfind("\n",0,absolute_start)+1
    line_end=full.find("\n",absolute_end)
    if line_end<0:line_end=len(full)
    after=full[line_end+1:].splitlines()[:4]
    before=full[:line_start].splitlines()[-4:]
    if _CANCEL.search(" ".join((*before,full[line_start:line_end],*after))):
        return True
    # A later pure heading can delimit the current answer, but an
    # adjacent direct stale/obsolete note must not be silently clipped.
    cursor=line_end+1
    for n,match in enumerate(re.finditer(r"[^\r\n]+",full[cursor:])):
        if n==4:
            break
        pos=cursor+match.start()
        if pos==following_limit:
            continue  # only the independently classified pure heading
        if _section_start(_scope_key(match[0])) is not None:
            return True
    return False


def general_topic_question(question, locale, course_title):
    """A recognized qualitative query must not fall back to loose word hits."""
    return _query(question,locale,course_title) is not None


def selected_question_excerpt(source, *, question, locale, document_id, course_title):
    """Return a truthful partial local answer with immutable literal citation."""
    end_at=time.monotonic()+_MAX_SECONDS
    def alive(): return time.monotonic()<end_at
    lookup=_query(question,locale,course_title)
    if (lookup is None or type(source) is not FullSyllabusContext
            or source.document_id!=document_id or source.coverage!="manifest_verified"
            or not source.spans or len(source.spans)>_MAX_SPANS
            or source.utf8_bytes>_MAX_BYTES or len(source.full_text)>_MAX_BYTES
            or not alive()):
        return None
    method,tokens=lookup
    if source_conflict(source,local_prefix=True) or not alive() or not broad_identity_clear(source,course_title) or not alive():
        return None
    scope=_current_scope(source)
    if scope is None or not alive():
        return None
    cut=noncurrent_section_end(source,len(source.full_text),alive)
    if cut is None:
        return None
    scope=min(scope,cut)
    pure_forward=standalone_noncurrent_boundary(source,cut)
    if cut<len(source.full_text) and not pure_forward:
        return None  # an ambiguous direct qualification can modify the prior excerpt
    following_limit=cut if pure_forward and cut==scope else None
    root=False; blocked_section=False; candidate=None; nonempty=0
    for i,span in enumerate(source.spans):
        if not alive():return None
        for match in re.finditer(r"[^\r\n]+",span.excerpt):
            if not alive():return None
            raw=match[0];line=raw.strip()
            if not line:continue
            nonempty+=1
            key=" ".join(line.casefold().split())
            start=match.start()+len(raw)-len(raw.lstrip());stop=start+len(line)
            # Competing claims about this exact topic (even beyond our local
            # boundary) are a veto, never grounds for choosing a version.
            if (_matches_subject(line,tokens) and
                    (_QUALIFIER.search(line) or v._flags(line)&{"negated","exception"})):
                return None
            if span.start+stop>scope:
                continue
            title=v._LOCAL_OVERVIEW_TITLE.fullmatch(key)
            if (title and title["title"]) or (course_title and key==" ".join(course_title.casefold().split())):
                root=True;continue
            # The already-reviewed exact no-prerequisite front-matter role
            # is not a material section. It cannot establish/reopen root or
            # excuse named/qualified/later prerequisites; only skip the same
            # standalone leading metadata before a positive current title.
            if (not root and not blocked_section and nonempty<=4
                    and v._LOCAL_NO_PREREQ_METADATA.fullmatch(key)):
                continue
            if _NON_CURRENT_SECTION.fullmatch(key) or _QUALIFIER.search(line) and len(line)<100:
                # Do not promote a subordinate/reference section into
                # course content, even when its own text matches a topic.
                blocked_section=True;continue
            # Inspect entire containing line for scope/qualifications, but
            # never return its unrelated sentences or private tails.
            if (not _safe(line) or _QUALIFIER.search(line) or _CANCEL.search(line)
                    or v._flags(line)&{"negated","exception","optional"}):
                continue
            # A direct course-level statement can establish root only at
            # the front of the selected document, not reopen a later section.
            if i<4 and _ROOT.match(line) and not blocked_section:
                root=True
            if candidate is not None or not root or blocked_section or not re.search(r"[.!。]$",line):
                continue
            row=_TOPIC_ROW.fullmatch(line)
            if "|" in line and (row is None or line.count("|")!=1):
                continue
            body=row["body"] if row else line
            label=row["label"] if row else ""
            for item in _SENTENCES.finditer(body):
                sentence=item[0].strip()
                # A topic label may bind only its single complete body
                # sentence, never borrow evidence across a multi-cell or
                # multi-sentence row. For regular prose cite just the one
                # independently qualified complete sentence.
                bound=bool(row and sentence==body)
                effective_label=label if bound else ""
                combined=(effective_label+" "+sentence if bound else sentence)
                quote=line if bound else sentence
                offset=start if bound else start+(row.start("body") if row else 0)+item.start()+len(item[0])-len(item[0].lstrip())
                end=offset+len(quote)
                if (not quote or len(quote)>_MAX_QUOTE or not _safe(quote) or _SENSITIVE.search(quote)
                        or _CONTRAST.search(sentence) or _NEW_SUBJECT.search(sentence) or ";" in sentence
                        or _QUALIFIER.search(quote) or _CANCEL.search(quote)
                        or any(c.isnumeric() or c in "%№" for c in quote)
                        or v._flags(quote)&{"negated","exception","optional","mandatory"}
                        or not _matches_subject(combined,tokens) or not _DESCRIPTIVE.match(sentence)
                        or not _method_clear(sentence,effective_label,tokens,method)):
                    continue
                # At least five substantive words beyond query/labels; an
                # echoed topic or generic promise is not a helpful excerpt.
                detail=set(_anchors(sentence))-set(tokens)-_STOP-_GENERIC
                if len(detail)<5:
                    continue
                if (span.excerpt.count(quote)!=1 or source.full_text.count(quote)!=1
                        or not v._focused_neighbors_clear(source,i,start,stop,following_limit=following_limit)
                        or _adjacent_cancel(source,span.start+start,span.start+stop,
                                            following_limit=following_limit)):
                    continue
                # Verify exact sentence offsets within the full original
                # stored line. Never echo nonselected context or repair OCR.
                try:
                    located=v._locate(quote,source,[s.start for s in source.spans])
                except v.ValidationError:
                    continue
                if located.text==quote and tuple(located.ranges)==((i,offset,end),):
                    candidate=(i,offset,end,quote)
                    break
    if candidate is None or not alive():return None
    # One first exact useful passage, no arbitrary relevance ranking or
    # assertion that among multiple passages it is the definitive method.
    i,start,stop,quote=candidate
    span=source.spans[i]
    citation=v.Citation(span.chunk_id,span.locator,start,stop,
                        sha256((span.locator+"\0"+quote).encode()).hexdigest())
    return v.ValidatedAnswer("partial","grounded",INTRO[locale]+"\n«"+quote+"» [1]",(citation,))
