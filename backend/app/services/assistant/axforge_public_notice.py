"""Immutable, versioned disclosure to bind both proof and user acceptance."""
from collections.abc import Mapping
from hashlib import sha256
from types import MappingProxyType
import json

VERSION="axforge-public-eea-overnight-ram-v1"
DISCLOSURE: Mapping[str,str]=MappingProxyType({
    "en":"AxForge receives only independently reviewed excerpts from this public syllabus. We never send your chat, identity or uploads. The network edge is in Germany and inference is in Sweden. AxForge can retain recent prompts and replies in account memory until overwritten or its nightly restart. Turning this off does not change your regular course chat.",
    "ru":"AxForge получает только независимо проверенные выдержки из этого открытого силлабуса. Мы не отправляем ваш чат, данные о вас или загруженные файлы. Сетевой узел находится в Германии, обработка — в Швеции. AxForge может хранить недавние запросы и ответы в оперативной памяти аккаунта до замены или ночного перезапуска. Отзыв согласия не меняет работу обычного чата курса.",
    "kk":"AxForge осы ашық силлабустан тәуелсіз тексерілген үзінділерді ғана алады. Чат, жеке деректер немесе жүктелген файлдар жіберілмейді. Желі түйіні Германияда, өңдеу Швецияда. AxForge соңғы сұраулар мен жауаптарды олар ауыстырылғанға немесе түнгі қайта іске қосуға дейін аккаунттың жедел жадында сақтай алады. Келісімді қайтарып алу кәдімгі курс чатына әсер етпейді.",
})
DIGEST=sha256(json.dumps(dict(DISCLOSURE),ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()
