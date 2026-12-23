"""제공사 공통 인터페이스와 에러 분류.

모든 provider(claude, gpt, gemini, vllm)는 Provider 를 상속해서
- 공통 형식(schemas/openai.py)의 요청을 받아
- 제공사 API 를 호출하고
- 결과를 다시 공통 형식으로 돌려준다.

실패는 반드시 ProviderError 의 하위 클래스로 바꿔서 던진다.
fallback / AIMD / circuit breaker 는 제공사 이름이나 HTTP 코드를 보지 않고
이 에러 클래스의 세 가지 속성만 보고 판단한다.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from gateway.schemas.openai import ChatChunk, ChatRequest, ChatResponse

# ---------------------------------------------------------------------------
# 에러 분류
# ---------------------------------------------------------------------------


class ProviderError(Exception):
    """provider 호출 실패의 공통 부모.

    세 속성이 각 모듈의 판단 기준이다.
    - fallback_ok : True 면 fallback 이 다음 후보로 넘어간다.
    - overload    : True 면 AIMD 가 동시성 한도를 줄인다. (제공사가 "너무 많다"고 말한 경우)
    - breaker_failure : True 면 circuit breaker 가 실패로 센다. (제공사 쪽 문제인 경우)
    """

    fallback_ok: bool = True
    overload: bool = False
    breaker_failure: bool = True
    # 모든 후보가 실패했을 때 클라이언트에 돌려줄 HTTP 상태와 OpenAI 에러 type
    http_status: int = 502
    error_type: str = "api_error"

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.status_code = status_code  # 제공사가 준 원래 HTTP 코드 (없으면 None)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(provider={self.provider!r}, "
            f"status={self.status_code}, message={self.message!r})"
        )


class RateLimited(ProviderError):
    """429. 제공사가 요청이 너무 많다고 함 → 동시성을 줄이고 다른 후보로."""

    overload = True
    http_status = 429
    error_type = "rate_limit_error"

    def __init__(self, message: str, *, retry_after: float | None = None, **kw) -> None:
        super().__init__(message, **kw)
        self.retry_after = retry_after  # Retry-After 헤더 (초). 없으면 None


class ProviderTimeout(ProviderError):
    """연결/응답 타임아웃. 과부하 신호로 보고 AIMD 도 줄인다."""

    overload = True
    http_status = 504
    error_type = "timeout_error"


class ServerError(ProviderError):
    """5xx 또는 연결 실패. 제공사 쪽 장애."""

    # 529(Anthropic overloaded), 503 은 과부하 의미라 생성 시 overload 를 켤 수 있게 함
    def __init__(self, message: str, *, overload: bool = False, **kw) -> None:
        super().__init__(message, **kw)
        self.overload = overload


class AuthError(ProviderError):
    """401/403. 우리 쪽 키 설정 문제.

    다른 제공사는 키가 따로라서 폴백은 하지만,
    제공사가 아픈 게 아니므로 circuit breaker 실패로 세지 않는다.
    (세면 키 하나 잘못 넣었을 때 멀쩡한 제공사가 OPEN 이 되어 원인이 가려진다)
    """

    breaker_failure = False
    http_status = 502
    error_type = "authentication_error"


class BillingError(ProviderError):
    """402 또는 크레딧 소진. 그 제공사 계정의 결제 문제.

    요청은 멀쩡하고 계정은 제공사마다 따로라서 다른 후보로는 성공할 수 있다 → 폴백한다.
    제공사가 아프거나 바쁜 게 아니므로 AIMD·circuit breaker 에는 반영하지 않는다.
    """

    breaker_failure = False
    http_status = 402
    error_type = "billing_error"


class ModelNotFound(ProviderError):
    """404. 그 제공사에 모델이 없음 (폐기·이름 오타·계정에 미제공).

    요청 자체는 멀쩡하고 그 제공사 설정만의 문제라 다른 후보로는 성공할 수 있다 → 폴백한다.
    제공사가 아픈 건 아니므로 AIMD·circuit breaker 에는 반영하지 않는다.
    """

    breaker_failure = False
    http_status = 404
    error_type = "invalid_request_error"


class BadRequest(ProviderError):
    """400/422 등. 요청 자체가 잘못됨 → 다른 제공사로 보내도 같으므로 바로 반환."""

    fallback_ok = False
    breaker_failure = False
    http_status = 400
    error_type = "invalid_request_error"


# 크레딧 소진을 400 이나 429 로 주는 경우가 있어 메시지로 구분한다. (docs/provider-notes.md)
# "exceeded your current quota" 는 넣지 않는다: 잠깐의 요청 한도 초과에도 쓰는 문구라 결제 문제로 단정할 수 없다.
_OUT_OF_CREDIT_PHRASES = (
    "credit balance is too low",  # Anthropic
    "no credits remaining",       # OpenAI
)


def _is_out_of_credit(message: str) -> bool:
    text = message.lower()
    return any(phrase in text for phrase in _OUT_OF_CREDIT_PHRASES)


def classify_http_error(
    status_code: int,
    message: str,
    *,
    provider: str,
    retry_after: float | None = None,
) -> ProviderError:
    """제공사의 HTTP 에러 응답을 공통 에러로 바꾼다. 모든 provider 가 이 함수를 쓴다."""
    kw = {"provider": provider, "status_code": status_code}
    if status_code == 402 or (status_code in (400, 429) and _is_out_of_credit(message)):
        return BillingError(message, **kw)
    if status_code == 429:
        return RateLimited(message, retry_after=retry_after, **kw)
    if status_code in (401, 403):
        return AuthError(message, **kw)
    if status_code == 404:
        return ModelNotFound(message, **kw)
    if status_code == 408:
        return ProviderTimeout(message, **kw)
    if status_code in (503, 529):
        return ServerError(message, overload=True, **kw)
    if status_code >= 500:
        return ServerError(message, **kw)
    return BadRequest(message, **kw)


def parse_retry_after(value: str | None) -> float | None:
    """Retry-After 헤더(초 단위 숫자)를 float 로. 날짜 형식 등은 무시하고 None."""
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def error_message_from_body(body: bytes | str) -> str:
    """에러 응답 본문에서 사람이 읽을 메시지를 뽑는다.

    OpenAI/vLLM: {"error": {"message": ...}}, Anthropic: {"error": {"message": ...}},
    Gemini: {"error": {"message": ...}} 로 세 곳 모두 모양이 같다. 아니면 본문 앞부분을 그대로.
    """
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    try:
        data = json.loads(text)
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if isinstance(err, str):
            return err
    except ValueError:
        pass
    return text[:500] or "(empty body)"


# ---------------------------------------------------------------------------
# provider 인터페이스
# ---------------------------------------------------------------------------


class Provider(ABC):
    """제공사 어댑터의 공통 부모.

    인자 model 은 router 가 별칭을 풀어서 넘겨준 "실제 모델 이름"이다.
    request.model 에는 클라이언트가 보낸 별칭이 그대로 들어 있으니 제공사로 보내면 안 된다.
    """

    def __init__(self, name: str) -> None:
        self.name = name  # 설정 파일의 provider 키 (claude, gpt, gemini, local ...)

    @abstractmethod
    async def chat(self, request: ChatRequest, model: str) -> ChatResponse:
        """stream=false 호출. 실패하면 ProviderError 를 던진다."""

    @abstractmethod
    def chat_stream(self, request: ChatRequest, model: str) -> AsyncIterator[ChatChunk]:
        """stream=true 호출. ChatChunk 를 하나씩 내보내는 async generator.

        첫 청크를 내보내기 전에 실패하면 ProviderError 를 던져서 폴백이 가능하게 하고,
        중간에 실패하면 역시 ProviderError 를 던지되 폴백 여부는 fallback.py 가 정한다.
        """

    async def aclose(self) -> None:
        """HTTP 클라이언트 등 자원 정리. 필요한 provider 만 오버라이드."""
        return None
