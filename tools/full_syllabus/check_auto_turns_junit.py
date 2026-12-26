"""Fail closed unless the required native Auto tests ran once and passed."""
from collections import Counter
from pathlib import Path
import sys
from xml.etree import ElementTree

GENERAL_MODULE = "backend.tests.test_general_question_excerpt"
LOCAL_REPLAY = "test_native_auto_local_zero_exact_source_history_and_replay"
ACCOUNTED = "test_native_accounted_invalid_origin_recovers_exact_local_once"
REQUIRED_GENERAL = {
    (GENERAL_MODULE, f"{LOCAL_REPLAY}[{locale}]") for locale in ("en", "ru", "kk")
} | {(GENERAL_MODULE, ACCOUNTED)}


def verify(report: Path) -> int:
    cases = ElementTree.parse(report).getroot().iter("testcase")
    native = [case for case in cases if case.get("name", "").startswith("test_native_")]
    identities = Counter((case.get("classname", ""), case.get("name", "")) for case in native)
    if any(count != 1 for count in identities.values()):
        raise ValueError("Duplicate Auto native testcase identity.")
    if not REQUIRED_GENERAL.issubset(identities):
        raise ValueError("General-query native en, ru, kk and accounted cases must each execute.")
    # Raw/renamed parameters, extra locales, or copies under any other
    # classname are not among the four reviewed identities.
    general_family = {
        (module, name) for module, name in identities
        if name == LOCAL_REPLAY or name.startswith(f"{LOCAL_REPLAY}[")
        or name == ACCOUNTED or name.startswith(f"{ACCOUNTED}[")
    }
    if general_family != REQUIRED_GENERAL:
        raise ValueError("Unexpected general-query native testcase identity.")
    if any(not case.get("classname") or case.find(result) is not None
           for case in native for result in ("skipped", "error", "failure")):
        raise ValueError("Auto native cases must execute without skips, errors or failures.")
    return len(native)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: check_auto_turns_junit.py REPORT.xml")
    try:
        count = verify(Path(sys.argv[1]))
    except (OSError, ElementTree.ParseError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    print(f"Verified {count} Auto native cases, including all four required general-query cases.")


if __name__ == "__main__":
    main()
