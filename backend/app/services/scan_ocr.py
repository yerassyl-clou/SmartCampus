"""Offline OCR with a bounded, line-based pass over ruled tables."""
from collections import Counter
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageOps
import tesserocr as tess

MODELS = str(Path(__file__).with_name("tessdata"))
MAX_CELLS = 160
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")


def deskew(image):
    # Scanner streaks can dominate the projection of an otherwise white page.
    streaks = np.flatnonzero((np.asarray(image) < 160).mean(axis=0) > .7)
    if len(streaks) < image.width * .02:
        for x in streaks:
            image.paste(255, (max(x - 1, 0), 0, x + 2, image.height))
    ratio = min(720 / image.width, 1440 / image.height, 1)
    small = image.resize((max(1, round(image.width * ratio)), max(1, round(image.height * ratio))))

    def projection(angle):
        counts = (np.asarray(small.rotate(angle, fillcolor=255)) < 180).sum(axis=1)
        return np.sum(counts * counts)

    angle = max(np.arange(-5, 5.01, .25), key=projection)
    angle = max(np.arange(angle - .24, angle + .25, .04), key=projection)
    return image.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=255)


def groups(indices, gap):
    return np.split(indices, np.flatnonzero(np.diff(indices) > gap) + 1)


def centers(indices, gap=6):
    return [round((part[0] + part[-1]) / 2) for part in groups(indices, gap) if len(part)]


def grid_rows(image):
    # A candidate row has long parallel rules and vertical dividers that
    # span its height. Contrast against adjacent lines rejects gray paper.
    gray = np.array(image, dtype=np.int16)
    above = np.roll(gray, 5, axis=0)
    below = np.roll(gray, -5, axis=0)
    dark = (gray < 215) & (np.maximum(above, below) - gray > 34)
    line = dark.copy()
    for delta in (-2, -1, 1, 2):
        line |= np.roll(dark, delta, axis=0)
    distance = image.width // 24
    area = (line & np.roll(line, distance, 1) & np.roll(line, -distance, 1)).sum(axis=1)
    rules = centers(np.flatnonzero(area > image.width * .39), 8)
    for top, bottom in zip(rules, rules[1:]):
        if not 23 <= bottom - top <= 520:
            continue
        band = gray[top + 2:bottom - 1] < 203
        vertical = (band | np.roll(band, 1, 1) | np.roll(band, -1, 1)).mean(axis=0)
        dividers = centers(np.flatnonzero(vertical > .9))
        if 3 <= len(dividers) <= 10 and dividers[-1] - dividers[0] > image.width * .5:
            yield top, bottom, dividers


def joined_lines(cell):
    """Rejoin a wrapped address on a single baseline before reading it."""
    ink = np.asarray(cell) < 158
    pieces = []
    for rows in groups(np.flatnonzero(ink.sum(axis=1) >= 2), 4):
        if len(rows) < 8:
            continue
        columns = np.flatnonzero(ink[rows[0]:rows[-1] + 1].sum(axis=0) > 1)
        if len(columns):
            pieces.append(cell.crop((max(0, columns[0] - 1), max(0, rows[0] - 1),
                                     columns[-1] + 2, rows[-1] + 2)))
    if not 1 <= len(pieces) <= 4:
        return None
    result = Image.new("L", (sum(p.width + 1 for p in pieces), max(p.height for p in pieces)), 255)
    x = 0
    for piece in pieces:
        result.paste(piece, (x, int((result.height - piece.height) * .62)))
        x += piece.width + 1
    return result


def corroborate_name(cells):
    # A scan can confuse the last lowercase L of a word with 1 or ].
    # Require the exact corrected token in this row's own address.
    addresses = [s.split("@", 1)[0].lower().split(".") for s in cells if EMAIL.fullmatch(s)]
    if not addresses or not cells:
        return

    def confirmed(match):
        candidate = match[1] + "l"
        return candidate if any(candidate.lower() in tokens for tokens in addresses) else match[0]

    cells[0] = re.sub(r"\b([A-Z][a-z]{2,})[1\]](?=[ .,\n]|$)", confirmed, cells[0])


class Recognizer:
    def __init__(self, stack):
        self.stack = stack
        self.api = stack.enter_context(tess.PyTessBaseAPI(path=MODELS, lang="eng"))
        self.alternate = None

    def multilingual(self):
        if self.alternate is None:
            self.alternate = self.stack.enter_context(tess.PyTessBaseAPI(path=MODELS, lang="rus+eng"))
        return self.alternate

    @staticmethod
    def capture(api, image, mode):
        api.SetPageSegMode(mode)
        api.SetImage(image)
        api.SetSourceResolution(216)
        if not api.Recognize(timeout=12000):
            raise RuntimeError("recognition timeout")
        return api.GetUTF8Text().strip(), api.MeanTextConf()

    def cell(self, crop):
        ink = np.asarray(crop) < 146
        columns = np.flatnonzero(ink.sum(axis=0) >= 3)
        words = [g for g in groups(columns, 34) if len(g) > 3 or ink[:, g].sum() > 15]
        if not words:
            return ""
        trimmed = crop.crop((max(0, words[0][0] - 6), 0, words[-1][-1] + 7, crop.height))
        mode = tess.PSM.SINGLE_LINE if crop.height <= 55 else tess.PSM.SINGLE_BLOCK
        padded = ImageOps.expand(trimmed, 14, fill=255)
        raw, confidence = self.capture(self.api, padded, mode)
        text = " ".join(raw.split())
        if 5 <= len(text) <= 100 and ("@" in text or re.search(r"\.[a-zA-Z]{2,4}$", text)):
            baseline = joined_lines(crop)
            if baseline:
                value, _ = self.capture(self.api, ImageOps.expand(baseline, 10, fill=255), tess.PSM.SINGLE_LINE)
                value = "".join(value.split()).replace("(@", "@")
                if EMAIL.fullmatch(value):
                    return value
        if confidence < 66 and "@" not in text and ("%" not in text or len(text) > 8):
            other, score = self.capture(self.multilingual(), padded, mode)
            # A single Latin word misread in Cyrillic is not evidence
            # that the language of an English cell has changed.
            cyrillic = len(re.findall("[А-Яа-яЁё]", other))
            if score > confidence and cyrillic >= max(3, 2 * len(re.findall("[A-Za-z]", other))):
                return " ".join(other.split())
        return text

    def check_percentages(self, body, text):
        # Re-read only uncertain, unique numeric tokens. Require agreement
        # across thresholds and scales before changing any digit.
        if "%" not in text:
            return text
        candidates = []
        for item in tess.iterate_level(self.api.GetIterator(), tess.RIL.WORD):
            word = item.GetUTF8Text(tess.RIL.WORD) or ""
            if (re.fullmatch(r"\d{1,3}%", word) and item.Confidence(tess.RIL.WORD) < 85
                    and text.count(word) == 1):
                candidates.append((word, item.BoundingBox(tess.RIL.WORD)))
        for word, (left, top, right, bottom) in candidates[:8]:
            if right - left > 220 or bottom - top > 120:
                continue
            cut = body.crop((left - 3, top - 4, right + 3, bottom + 4))
            votes = Counter()
            for scale in (1, 2):
                image = cut.resize((cut.width * scale, cut.height * scale), Image.Resampling.LANCZOS)
                for threshold in (150, 195):
                    sample = image.point(lambda n: 255 if n > threshold else 0)
                    reading, score = self.capture(self.api, ImageOps.expand(sample, 16, fill=255),
                                                  tess.PSM.SINGLE_LINE)
                    if score >= 80 and re.fullmatch(r"\d{1,3}%", reading):
                        votes[reading] += 1
            if votes and votes.most_common(1)[0][1] >= 3:
                text = re.sub(r"(?<![\d.])" + word, votes.most_common(1)[0][0], text)
        return text

    def read(self, image, locator):
        if image.getextrema()[0] > 235:
            return
        image = deskew(image)
        body = image.copy()
        rows = []
        cells = 0
        for index, (top, bottom, xs) in enumerate(grid_rows(image), 1):
            cells += len(xs) - 1
            if cells > MAX_CELLS:
                break
            values = [self.cell(image.crop((x + 5, top + 5, y - 5, bottom - 5)))
                      for x, y in zip(xs, xs[1:]) if y - x >= 15]
            if sum(bool(cell) for cell in values) >= 2:
                corroborate_name(values)
                rows.append((f"{locator},row:{index}", " | ".join(values)))
                body.paste(255, (xs[0] - 3, top - 2, xs[-1] + 3, bottom + 2))
        text, confidence = self.capture(self.api, body, tess.PSM.AUTO)
        text = self.check_percentages(body, text)
        if confidence < 66 and len(text) > 40:
            other, score = self.capture(self.multilingual(), body, tess.PSM.AUTO)
            if score > confidence and re.search("[А-Яа-я]{3}", other):
                text = other
        if text:
            yield locator, text
        yield from rows
