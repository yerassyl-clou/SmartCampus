"""CI-only JUnit gate: reject false green native execution receipts."""
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from tools.full_syllabus import check_auto_turns_junit as guard

# Literal pytest node identities, not derived from the guard's required set.
MODULE = "backend.tests.test_general_question_excerpt"
AUTO_MODULE = "backend.tests.test_auto_chat_turns"
REPLAY = "test_native_auto_local_zero_exact_source_history_and_replay"
ACCOUNTED = "test_native_accounted_invalid_origin_recovers_exact_local_once"
GENERAL = [(MODULE, f"{REPLAY}[{locale}]") for locale in ("en", "ru", "kk")] + [(MODULE, ACCOUNTED)]
OTHER = (AUTO_MODULE, "test_native_example")


def report(tmp_path: Path, identities, *, result=None, bad_identity=None) -> Path:
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", name="pytest")
    for module, name in identities:
        case = ET.SubElement(suite, "testcase", classname=module, name=name)
        if (module, name) == bad_identity:
            ET.SubElement(case, result)
    path = tmp_path / "report.xml"
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return path


def test_all_exact_general_native_and_other_native_pass(tmp_path):
    assert guard.verify(report(tmp_path, [*GENERAL, OTHER])) == 5


@pytest.mark.parametrize("missing", GENERAL)
def test_each_required_native_case_must_be_present(tmp_path, missing):
    with pytest.raises(ValueError, match="must each execute"):
        guard.verify(report(tmp_path, [item for item in [*GENERAL, OTHER] if item != missing]))


@pytest.mark.parametrize("duplicate", [*GENERAL, OTHER])
def test_duplicate_native_case_fails(tmp_path, duplicate):
    with pytest.raises(ValueError, match="Duplicate"):
        guard.verify(report(tmp_path, [*GENERAL, OTHER, duplicate]))


@pytest.mark.parametrize("bad_identity", [*GENERAL, OTHER])
@pytest.mark.parametrize("result", ["skipped", "error", "failure"])
def test_native_non_success_fails(tmp_path, bad_identity, result):
    with pytest.raises(ValueError, match="without skips, errors or failures"):
        guard.verify(report(tmp_path, [*GENERAL, OTHER], result=result, bad_identity=bad_identity))


def test_raw_unparameterized_or_wrong_module_never_substitutes(tmp_path):
    old_raw = [(MODULE, REPLAY), (MODULE, ACCOUNTED)]
    wrong_module = [(AUTO_MODULE, GENERAL[0][1]), *GENERAL[1:]]
    for cases in (old_raw, wrong_module):
        with pytest.raises(ValueError, match="must each execute"):
            guard.verify(report(tmp_path, cases))


@pytest.mark.parametrize("extra", [
    (MODULE, REPLAY), (MODULE, f"{REPLAY}[fr]"), (MODULE, f"{ACCOUNTED}[0]"),
    (AUTO_MODULE, f"{REPLAY}[en]"), (AUTO_MODULE, ACCOUNTED),
])
def test_extra_general_family_id_does_not_pass(tmp_path, extra):
    with pytest.raises(ValueError, match="Unexpected"):
        guard.verify(report(tmp_path, [*GENERAL, OTHER, extra]))


def test_empty_and_malformed_report_fail(tmp_path):
    with pytest.raises(ValueError, match="must each execute"):
        guard.verify(report(tmp_path, []))
    path = tmp_path / "bad.xml"
    path.write_text("<testsuites>")
    with pytest.raises(ET.ParseError):
        guard.verify(path)
