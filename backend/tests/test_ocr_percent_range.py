"""Synthetic numeric evidence; never a corpus-specific substitution table."""
from collections import deque
from pathlib import Path
import importlib.util

from PIL import Image
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "_scan_ocr_numeric_test", Path(__file__).resolve().parents[1] / "app/services/scan_ocr.py"
)
ocr = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ocr)


class Word:
    def __init__(self, text, box, confidence):
        self.text = text
        self.box = box
        self.confidence = confidence

    def GetUTF8Text(self, _):
        return self.text

    def BoundingBox(self, _):
        return self.box

    def Confidence(self, _):
        return self.confidence


class Api:
    def __init__(self, words):
        self.words = words

    def GetIterator(self):
        return self.words


def fixture(monkeypatch, words, readings=(), *, low=False):
    api = Api([Word(*w) for w in words])
    monkeypatch.setattr(ocr.tess, "iterate_level", lambda it, _: iter(it))
    engine = object.__new__(ocr.Recognizer)
    engine.low_resolution = low
    engine.remaining_checks = ocr.MAX_PERCENT_CHECKS
    engine.remaining_percent_rescues = ocr.MAX_PERCENT_RESCUES
    queued = deque(readings)
    calls = []

    def capture(_api, image, mode, **options):
        calls.append((image.size, mode, options))
        return queued.popleft()

    engine.capture = capture
    return engine, api, Image.new("L", (400, 240), 255), calls


@pytest.mark.parametrize("raw", ["75–79%", "75 % − 79 ％", "75% - 79%"])
def test_range_typography_normalizes_without_changing_digits(raw):
    assert ocr.percentage_key(raw) == "75-79%"
    assert ocr.percentage_key(raw.replace("79", "19")) == "75-19%"
    assert ocr.percentage_key(raw.replace("79", "7 9")) is None


def test_high_confidence_whole_range_preserves_original(monkeypatch):
    words = [("75–79%", (40, 20, 121, 45), 95)]
    engine, api, image, calls = fixture(monkeypatch, words)
    assert engine.check_percentages(api, image, "75–79%") == "75–79%"
    assert not calls


def test_middle_confidence_range_rereads_both_endpoints(monkeypatch):
    words = [("75", (40, 20, 65, 45), 82), ("–", (68, 30, 78, 36), 86),
             ("79%", (81, 20, 125, 45), 85)]
    engine, api, image, calls = fixture(monkeypatch, words, [("75-79%", 88), ("75%-79%", 83)])
    assert engine.check_percentages(api, image, "75 – 79%") == "75 – 79%"
    assert len(calls) == 2
    assert calls[0][0][0] >= words[2][1][2] - words[0][1][0]


@pytest.mark.parametrize("text,words", [
    ("75 - 7 9%", [("75", (10, 20, 35, 44), 92), ("-", (40, 30, 48, 34), 92),
                    ("7", (60, 20, 70, 44), 93), ("9%", (73, 20, 106, 44), 96)]),
    ("75X79%", [("75X79%", (20, 20, 120, 44), 96)]),
])
def test_split_or_unmapped_suffix_cannot_pass_as_confident_percent(monkeypatch, text, words):
    engine, api, image, _ = fixture(monkeypatch, words, [("75-79%", 95), ("75-79%", 96)])
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, text)


def test_cross_line_hyphen_cannot_attach_unrelated_grading_numbers(monkeypatch):
    words = [("75", (10, 20, 35, 44), 92), ("-", (40, 30, 48, 34), 92),
             ("79%", (50, 68, 97, 92), 95)]
    engine, api, image, calls = fixture(monkeypatch, words)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "75 - 79%")
    assert not calls


def test_unlikely_range_reread_uses_all_three_variants_and_only_one_digit(monkeypatch):
    words = [("75–19%", (40, 20, 140, 45), 67)]
    readings = [("75-19%", 68), ("75-79%", 50), ("75-79%", 96), ("75-79%", 71), ("75-79%", 66)]
    engine, api, image, calls = fixture(monkeypatch, words, readings)
    assert engine.check_percentages(api, image, "Range: 75–19%") == "Range: 75–79%"
    assert len(calls) == 5
    assert [c[2]["timeout"] for c in calls[-3:]] == [1800, 1800, 1800]
    assert engine.remaining_percent_rescues == ocr.MAX_PERCENT_RESCUES - 1


@pytest.mark.parametrize(("primary","readings"), [
    (67, [("75-19%", 80), ("75-79%", 50), ("75-79%", 96), ("75-79%", 71), ("75-79%", 66)]),
    (67, [("75-19%", 68), ("75-79%", 50), ("75-79%", 96), ("75-19%", 71), ("75-79%", 66)]),
    (67, [("75-19%", 68), ("75-79%", 50), ("74-79%", 96), ("74-79%", 71), ("74-79%", 66)]),
    (88, [("75-19%", 68), ("75-79%", 50), ("75-79%", 96), ("75-79%", 71), ("75-79%", 66)]),
])
def test_credible_conflict_two_digits_or_primary_high_remain_uncertain(monkeypatch, primary, readings):
    engine, api, image, _ = fixture(monkeypatch, [("75-19%", (40, 20, 140, 45), primary)], readings)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "75-19%")


def test_low_dpi_never_attempts_rescue(monkeypatch):
    engine, api, image, calls = fixture(monkeypatch, [("75-19%", (40, 20, 140, 45), 67)], low=True)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "75-19%")
    assert not calls


def test_rescue_timeout_stays_recoverable(monkeypatch):
    engine, api, image, _ = fixture(
        monkeypatch, [("75-19%", (40, 20, 140, 45), 67)], [("75-19%", 68), ("75-79%", 55)]
    )
    capture = engine.capture

    def timeout(api, image, mode, **options):
        if options.get("timeout") == 1800:
            raise RuntimeError("recognition timeout")
        return capture(api, image, mode, **options)

    engine.capture = timeout
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "75-19%")


@pytest.mark.parametrize("text,words", [
    ("75X79%", [("75X79%", (20, 20, 120, 44), 96)]),
    ("75X79%", [("79%", (90, 20, 120, 44), 96)]),
    ("79%X75", [("79%", (90, 20, 120, 44), 96)]),
    ("7 56%", [("7", (20, 20, 39, 44), 96), ("56%", (37, 20, 85, 44), 96)]),
])
def test_unmapped_or_overlapping_numeric_fragment_rejected_before_any_capture(monkeypatch, text, words):
    engine, api, image, calls = fixture(monkeypatch, words, [("79%", 96), ("79%", 96)])
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, text)
    assert not calls


@pytest.mark.parametrize("text", ["Q1:79%", "(79%)", "Grade(79%)"])
def test_ordinary_surrounding_label_or_parentheses_do_not_change_verified_percentage(monkeypatch, text):
    engine, api, image, calls = fixture(monkeypatch, [(text, (10, 20, 100, 44), 95)])
    assert engine.check_percentages(api, image, text) == text
    assert not calls


def test_single_digit_cannot_rescue_conflicting_missing_tens_glyph(monkeypatch):
    # Prior exact variant output disagrees even if confidence is lower.
    # Later high-scoring "4%" cannot override that uncertainty.
    readings = [("64%", 70), ("64%", 73), ("4%", 90), ("64%", 73), ("4%", 50)]
    engine, api, image, calls = fixture(monkeypatch, [("4%", (40, 20, 80, 45), 84)], readings)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "4%")
    assert len(calls) == 2


def test_same_value_rescue_requires_every_reread_to_agree(monkeypatch):
    readings = [("64%", 70), ("64%", 73), ("14%", 90), ("14%", 73), ("14%", 50)]
    engine, api, image, _ = fixture(monkeypatch, [("14%", (40, 20, 80, 45), 84)], readings)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "14%")


def test_range_rescue_cannot_correct_credible_primary(monkeypatch):
    readings = [("75-19%", 68), ("75-79%", 50), ("75-79%", 96), ("75-79%", 71), ("75-79%", 66)]
    engine, api, image, _ = fixture(monkeypatch, [("75-19%", (40, 20, 140, 45), 84)], readings)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "75-19%")


def test_changed_range_requires_broader_numeric_reread_support(monkeypatch):
    readings = [("75-19%", 50), ("75-19%", 55), ("75-79%", 96), ("75-79%", 71), ("75-79%", 66)]
    engine, api, image, _ = fixture(monkeypatch, [("75-19%", (40, 20, 140, 45), 67)], readings)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, "75-19%")


@pytest.mark.parametrize("text,words", [
    ("7 56%", [("7", (10, 20, 35, 44), 96), ("56%", (26, 20, 100, 44), 96)]),
    ("7.5 6%", [("7.5", (10, 20, 35, 44), 96), ("6%", (38, 20, 70, 44), 96)]),
    ("7. 56%", [("7.", (10, 20, 35, 44), 96), ("56%", (39, 20, 100, 44), 96)]),
    ("75 - 79%", [("75", (10, 20, 35, 44), 96), ("-", (40, 30, 48, 34), 96),
                  ("79%", (213, 20, 260, 44), 96)]),
    ("75 - 79%", [("75", (70, 20, 95, 44), 96), ("-", (40, 30, 48, 34), 96),
                  ("79%", (100, 20, 147, 44), 96)]),
])
def test_ambiguous_numeric_geometry_blocks_high_confidence_bypass(monkeypatch, text, words):
    engine, api, image, calls = fixture(monkeypatch, words)
    with pytest.raises(ocr.UncertainPercentage):
        engine.check_percentages(api, image, text)
    assert not calls


def test_adjacent_multiword_range_keeps_exact_high_confidence_text(monkeypatch):
    words = [("75", (10, 20, 35, 44), 96), ("-", (40, 30, 48, 34), 96),
             ("79%", (53, 20, 100, 44), 96)]
    engine, api, image, calls = fixture(monkeypatch, words)
    assert engine.check_percentages(api, image, "75 - 79%") == "75 - 79%"
    assert not calls
