"""Prospective Groq professional public-data scope; no runtime route or provider I/O.

The grammar does not prove a student's eligibility. The separate trusted
first-party epoch, exact contract and named provider consent remain mandatory.
"""
from hashlib import sha256
import json
import re
import unicodedata

SCHEMA = "groq-ordinary-professional-public-v1"
GATE = "SMARTCAMPUS_GROQ_PROFESSIONAL_PUBLIC_GATE"
MODE = "reviewed-adult-nonconsumer-v1"
NOTICE = "ordinary-groq-professional-public-v1"
# Only use this candidate for an account whose reviewed actual agreement
# identifies Groq LLC. A different contractual counterparty is NOT an alias.
CONTRACT_PARTY = "Groq LLC"
AGREEMENT_VERSION = "2026-06-22"
AGREEMENT_URL = "https://console.groq.com/docs/legal/services-agreement"
DISCLOSURE = {
    "en": ("Optional GroqCloud general-information help (Groq LLC). "
           "Only approved adult institutional or professional users may use it. We send a locally "
           "compiled short question about a recognised public topic, not your original free text, "
           "identity, course files, or chat history. Inference zero data retention is required; "
           "Groq can retain usage metadata, and its automatic volatile prompt cache expires after "
           "two hours of inactivity. Answers are general explanations, not verified course facts "
           "or professional advice. You can decline or withdraw and continue without Groq."),
    "ru": ("Необязательная справочная помощь GroqCloud (Groq LLC). Только для подтверждённых "
           "совершеннолетних пользователей допустимого "
           "институционального или профессионального контура. Отправляется локально сформированный "
           "короткий вопрос на распознанную публичную тему, а не ваш исходный свободный текст, "
           "личность, файлы курса или история чата. Требуется ZDR для inference; Groq может "
           "хранить метаданные использования, а автоматический временный кеш префикса истекает "
           "после двух часов бездействия. Ответы справочные, не проверенные факты курса и "
           "не профессиональные рекомендации. Можно отказаться или отозвать согласие."),
    "kk": ("GroqCloud жалпы ақпарат көмегі міндетті емес (Groq LLC). "
           "Тек расталған кәмелетке толған институционалдық немесе кәсіби пайдаланушыларға "
           "арналады. Жергілікті түрде құрастырылған, танылған ашық тақырып туралы қысқа "
           "сұрақ жіберіледі; бастапқы еркін мәтін, тұлға деректері, курс файлдары және чат "
           "тарихы жіберілмейді. Inference үшін ZDR қажет; Groq қолдану метадеректерін сақтай "
           "алады, ал уақытша префикс кэші екі сағат әрекетсіздіктен кейін жойылады. Жауаптар "
           "жалпы түсіндірме, курс бойынша расталған дерек немесе кәсіби кеңес емес. Келісімді "
           "қабылдамауға не кері қайтарып алуға болады."),
}

def _canonical(x):
    return json.dumps(x, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False)

NOTICE_SHA256 = sha256(_canonical(DISCLOSURE).encode("ascii")).hexdigest()

# Public terms under project-controlled vocabulary, not indexed student data.
# Actual public corpus / citation proof or separate non-course answer validator
# remains future work. Unknown topics and residual modifiers stay local.
TOPICS = {
    "recursion": ("recursion", "рекурсия", "рекурсия"),
    "binary search": ("binary search", "бинарный поиск", "екілік іздеу"),
    "confirmation bias": ("confirmation bias", "предвзятость подтверждения", "растау жаңсақтығы"),
    "photosynthesis": ("photosynthesis", "фотосинтез", "фотосинтез"),
    "evaporation": ("evaporation", "испарение", "булану"),
    "vector": ("vector", "вектор", "вектор"),
    "arithmetic mean": ("arithmetic mean", "среднее арифметическое", "арифметикалық орташа"),
    "scientific hypothesis": ("scientific hypothesis", "научная гипотеза", "ғылыми гипотеза"),
    "iteration": ("iteration", "итерация", "итерация"),
    "algorithm": ("algorithm", "алгоритм", "алгоритм"),
    "inertia": ("inertia", "инерция", "инерция"),
    "web accessibility": ("web accessibility", "веб-доступность", "веб-қолжетімділік"),
}
PATTERNS = {
    "en": (("what is {}?", "define"), ("what is {}", "define"), ("define {}", "define"), ("explain {}", "explain")),
    "ru": (("что такое {}?", "define"), ("что такое {}", "define"), ("определение {}", "define")),
    "kk": (("{} деген не?", "define"), ("{} деген не", "define"), ("{} туралы түсіндір", "explain")),
}
LOCALE = {"en": "English", "ru": "Russian", "kk": "Kazakh"}
FRAME = ("Provide a short general {kind} of {topic} in {language}. "
         "Do not give professional advice or invent course facts.")
VERSION = sha256(_canonical({
    "topics": TOPICS, "patterns": PATTERNS, "locales": LOCALE, "frame": FRAME,
    "compiler": "public-closed-v1",
}).encode("ascii")).hexdigest()
# Intended strict signed-recipient contract for a reviewed *future* verifier.
# Dynamic fields must additionally bind actual account/key/evidence, supported
# use_class and verified legal/non-consumer proof. Not accepted by the current
# ordinary recipient verifier and no environment flag mounts a route here.
MANIFEST_STATIC = {
    "schema": SCHEMA, "provider": "groq", "operator": CONTRACT_PARTY,
    "recipient": "groq-professional-inference-public-v1",
    "model": "openai/gpt-oss-20b", "url": "https://api.groq.com/openai/v1/chat/completions",
    "agreement_version": AGREEMENT_VERSION, "agreement_url": AGREEMENT_URL,
    "adult_and_nonconsumer_required": True, "free_no_paid": True, "inference_zdr": True,
    "prefix_cache": "volatile_2h_idle_automatic", "service_tier": "on_demand",
    "source_class": "compiled_public_topic", "compiler_sha": VERSION,
    "no_files_or_history": True, "no_remote_tools": True,
    "max_input_tokens": 1200, "max_output_tokens": 300,
    "notice": NOTICE, "notice_sha256": NOTICE_SHA256,
}

# Defense in depth only. Completeness comes from exact grammar and fixed
# outbound constants, not detection of all names or confidential statements.
_BAD = re.compile(r"https?://|www\.|@|\d|[<>\\/\[\]{}]")

def compile_public_question(raw: str, locale: str) -> str | None:
    """Return generated public question text, NOT provider admission.

    The caller must never send raw on a miss. No keyword/subsequence recovery,
    no user-defined topics, no tools or persistence directives.
    """
    if type(raw) is not str or type(locale) is not str or locale not in LOCALE:
        return None
    try:
        if not 0 < len(raw.encode("utf-8")) <= 600:
            return None
    except UnicodeEncodeError:
        return None
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in raw):
        return None
    key = " ".join(unicodedata.normalize("NFKC", raw).casefold().split())
    if _BAD.search(key):
        return None
    index = tuple(LOCALE).index(locale)
    for public_topic, translations in TOPICS.items():
        for template, intent in PATTERNS[locale]:
            if key == template.format(translations[index]):
                # Only compiler constants and a known public taxonomy term
                # enter the frame. No user bytes, account or course context.
                return FRAME.format(kind="explanation" if intent == "explain" else "definition",
                                    topic=public_topic, language=LOCALE[locale])
    return None
