"""Extract explicit dates only, retaining the exact source text for human review."""
from datetime import date, datetime
import re

DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4})\b",re.I)
WEEK = re.compile(r"\bweek\s+\d+\b",re.I)


def extract_candidates(text):
    candidates = []
    for line in text.splitlines():
        for match in DATE.finditer(line):
            literal = match.group()
            try:
                value = (date.fromisoformat(literal) if literal[0].isdigit()
                         else datetime.strptime(literal,"%B %d, %Y").date())
            except ValueError:
                continue
            candidates.append({"date":value.isoformat(),"literal":literal,"quote":line})
        for match in WEEK.finditer(line):
            candidates.append({"date":None,"literal":match.group(),"quote":line})
    return candidates
