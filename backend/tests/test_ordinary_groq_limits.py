from backend.app.services.ordinary_groq_limits import GroqLimitObservation, read_groq_limits


def test_groq_headers_are_rpd_and_tpm_only():
    assert read_groq_limits({
        "x-ratelimit-limit-requests": "100",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-limit-tokens": "8000",
        "x-ratelimit-remaining-tokens": "4512",
        "authorization": "never accessed",
    }) == GroqLimitObservation(100, 0, 8000, 4512)


def test_unknown_groq_limit_does_not_become_zero():
    assert read_groq_limits({}) == GroqLimitObservation(None, None, None, None)
    assert read_groq_limits(None) == GroqLimitObservation(None, None, None, None)


def test_reject_invalid_or_inconsistent_groq_limit_observations():
    assert read_groq_limits({
        "x-ratelimit-limit-requests": "100",
        "x-ratelimit-remaining-requests": "101",
        "x-ratelimit-limit-tokens": "1,800",
        "x-ratelimit-remaining-tokens": "0231",
    }) == GroqLimitObservation(100, None, None, None)
    assert read_groq_limits({
        "x-ratelimit-limit-requests": "0",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-limit-tokens": "8000\nsecret",
        "x-ratelimit-remaining-tokens": "9999999999",
    }) == GroqLimitObservation(None, None, None, None)
