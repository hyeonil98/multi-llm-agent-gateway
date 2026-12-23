"""providers/base.py: HTTP 코드 → 공통 에러 분류가 fallback/AIMD/breaker 판단에 맞는지."""

import pytest

from gateway.providers.base import (
    AuthError,
    BadRequest,
    BillingError,
    ModelNotFound,
    ProviderTimeout,
    RateLimited,
    ServerError,
    classify_http_error,
    parse_retry_after,
)


@pytest.mark.parametrize(
    "status, cls, fallback_ok, overload, breaker_failure",
    [
        (429, RateLimited, True, True, True),
        (408, ProviderTimeout, True, True, True),
        (500, ServerError, True, False, True),
        (503, ServerError, True, True, True),
        (529, ServerError, True, True, True),
        (401, AuthError, True, False, False),
        (403, AuthError, True, False, False),
        (400, BadRequest, False, False, False),
        (402, BillingError, True, False, False),
        (404, ModelNotFound, True, False, False),
        (422, BadRequest, False, False, False),
    ],
)
def test_classify(status, cls, fallback_ok, overload, breaker_failure):
    err = classify_http_error(status, "msg", provider="p")
    assert type(err) is cls
    assert err.fallback_ok is fallback_ok
    assert err.overload is overload
    assert err.breaker_failure is breaker_failure
    assert err.status_code == status
    assert err.provider == "p"


def test_rate_limited_keeps_retry_after():
    err = classify_http_error(429, "slow down", provider="p", retry_after=2.5)
    assert isinstance(err, RateLimited)
    assert err.retry_after == 2.5


@pytest.mark.parametrize(
    "value, expected",
    [("3", 3.0), ("0.5", 0.5), (None, None), ("", None), ("-1", None),
     ("Wed, 21 Oct 2026 07:28:00 GMT", None)],
)
def test_parse_retry_after(value, expected):
    assert parse_retry_after(value) == expected


@pytest.mark.parametrize(
    "status, message, cls",
    [
        (400, "Your credit balance is too low to access the Anthropic API.", BillingError),
        (429, "You have no credits remaining", BillingError),
        # 결제 문제로 단정할 수 없는 것은 원래 분류 그대로
        (400, "messages: field required", BadRequest),
        (429, "You exceeded your current quota", RateLimited),
    ],
)
def test_out_of_credit_is_detected_by_message(status, message, cls):
    assert type(classify_http_error(status, message, provider="p")) is cls
