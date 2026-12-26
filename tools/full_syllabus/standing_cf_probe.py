"""Manual protected connection and read checks. Never run a guard cycle."""
from contextlib import ExitStack
import json
import os
import re
import time

import psycopg

from . import standing_cf_operator_v2 as operator


def check(phase, action):
    start = time.monotonic()
    result = "failed"
    error = state = None
    value = None
    try:
        value = action()
        result = "ok" if value is not None else "empty"
    except Exception as exc:
        error = next((kind.__name__ for kind in (
            psycopg.OperationalError, psycopg.ProgrammingError, psycopg.Error,
            ValueError, KeyError, Exception,
        ) if isinstance(exc, kind)), "Exception")
        if isinstance(exc, psycopg.Error) and re.fullmatch("[0-9A-Z]{5}", exc.sqlstate or ""):
            state = exc.sqlstate
    print(json.dumps(dict(phase=phase, result=result, ms=int(1000*(time.monotonic()-start)),
                          error=error, sqlstate=state)), flush=True)
    return value


def main():
    if any(os.getenv(key) != expected for key, expected in {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY": "yerassyl-clou/SmartCampus",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_WORKFLOW_REF": "yerassyl-clou/SmartCampus/.github/workflows/standing-cf-probe.yml@refs/heads/main",
    }.items()):
        return 2
    with ExitStack() as stack:
        prod = check("PROD_CONNECT", lambda: stack.enter_context(operator._connection(
            os.environ["STANDING_CF_PROD_DSN"], "xfixvobhhzdvxajjwjlj",
            "sc_standing_cf_prod_operator_login", operator._PROD_ROLE)))
        if prod is None:
            return 1
        preview = check("PREVIEW_CONNECT", lambda: stack.enter_context(operator._connection(
            os.environ["STANDING_CF_PREVIEW_DSN"], "tuzspnktaesibhpecrzo",
            "sc_standing_cf_preview_reader_login", operator._PREVIEW_ROLE)))
        if preview is None:
            return 1
        for phase, read, db in (("PROD_READ", operator._prod, prod),
                                ("PREVIEW_READ", operator._preview, preview)):
            if check(phase, lambda: True if type(read(db)) is dict else None) is None:
                return 1
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        code = 1
    raise SystemExit(code)
