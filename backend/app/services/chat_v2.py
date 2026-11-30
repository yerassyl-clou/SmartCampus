"""Extractive response boundary. A provider may select supplied source IDs only."""
from typing import Protocol

LEAD = {"en":"The source says", "ru":"В источнике сказано", "kk":"Дереккөзде былай делінген"}
EMPTY = {"en":"I could not verify that in the course materials.",
         "ru":"В материалах курса не удалось подтвердить ответ.",
         "kk":"Курс материалдарынан жауапты растау мүмкін болмады."}


class Selector(Protocol):
    def __call__(self, question: str, locale: str, sources: list[dict]) -> str | None: ...


def answer(question, locale, sources, select: Selector):
    candidates = [s for s in sources[:4] if 0 < len(s["quote"].encode()) <= 600]
    selected = select(question,locale,candidates) if candidates else None
    match = next((s for s in candidates if s["chunk_id"] == selected),None)
    if not match:
        return {"kind":"insufficient","text":EMPTY[locale],"citations":[],"locale":locale}
    return {"kind":"grounded","text":f'{LEAD[locale]}: «{match["quote"]}»',
            "citations":[match],"locale":locale}
