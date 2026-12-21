"""OpenAI Chat Completions 호환 스키마.

게이트웨이의 공통 형식(공용어)이다.
- 클라이언트 요청은 ChatRequest 로 받는다.
- 각 provider 는 제공사 응답을 ChatResponse / ChatChunk 로 바꿔서 돌려준다.
- 실패는 ErrorResponse 형식으로 돌려줘야 OpenAI SDK 가 정상적으로 예외를 만든다.

참고: https://platform.openai.com/docs/api-reference/chat
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# 공통 Literal 타입
# ---------------------------------------------------------------------------

Role = Literal["system", "user", "assistant", "tool"]

# 제공사별 종료 이유는 provider 가 이 네 값 중 하나로 바꿔서 넣는다.
#   Claude stop_reason: end_turn/stop_sequence → stop, max_tokens → length,
#                       tool_use → tool_calls, refusal → content_filter
#   Gemini finishReason: STOP → stop (functionCall 이 있으면 tool_calls),
#                        MAX_TOKENS → length, SAFETY 등 → content_filter
FinishReason = Literal["stop", "length", "tool_calls", "content_filter"]
FINISH_REASONS: tuple[str, ...] = ("stop", "length", "tool_calls", "content_filter")


def _new_id() -> str:
    return f"chatcmpl-{uuid.uuid4().hex}"


def _now() -> int:
    return int(time.time())


# ---------------------------------------------------------------------------
# 메시지와 도구 호출
# ---------------------------------------------------------------------------


class FunctionCall(BaseModel):
    name: str
    # OpenAI 는 인자를 dict 가 아니라 "JSON 문자열"로 주고받는다.
    # Claude/Gemini 는 dict 로 주므로 provider 에서 json.dumps / json.loads 로 변환.
    arguments: str


class ToolCall(BaseModel):
    id: str
    type: Literal["function"] = "function"
    function: FunctionCall


class Message(BaseModel):
    """대화 메시지 한 개."""

    # 알 수 없는 필드(예: 제공사 확장 필드)는 버리지 않고 그대로 둔다.
    model_config = ConfigDict(extra="allow")

    role: Role
    # str: 일반 텍스트
    # list: 멀티모달 파트 배열 (예: [{"type": "text", ...}, {"type": "image_url", ...}])
    # None: tool_calls 만 있는 assistant 메시지
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None
    tool_calls: list[ToolCall] | None = None  # role=assistant 가 도구 호출을 요청할 때
    tool_call_id: str | None = None  # role=tool 일 때, 어떤 호출에 대한 결과인지


# ---------------------------------------------------------------------------
# 요청
# ---------------------------------------------------------------------------


class StreamOptions(BaseModel):
    # True 면 스트리밍 마지막 청크에 usage 가 실린다. 비용 지표에 필요.
    include_usage: bool = False


class ChatRequest(BaseModel):
    """POST /v1/chat/completions 요청 본문."""

    # 게이트웨이가 직접 쓰지 않는 파라미터(seed, logprobs 등)는 통과시킨다.
    # 받은 값은 model_extra 에 들어 있고, provider 가 지원 여부를 판단한다.
    model_config = ConfigDict(extra="allow")

    model: str  # 클라이언트가 부르는 별칭 (default, cheap, dev ...). router 가 실제 모델로 바꿈
    messages: list[Message] = Field(min_length=1)

    # --- 게이트웨이가 직접 보는 값 ---
    stream: bool = False  # chat.py / fallback 의 분기 기준
    stream_options: StreamOptions | None = None

    # --- provider 가 제공사 형식으로 변환하는 값 ---
    # max_tokens 는 구버전 이름, max_completion_tokens 는 신버전 이름. 둘 다 받는다.
    # Claude 는 max_tokens 가 필수라서 둘 다 없을 때의 기본값은 provider/설정에서 정한다.
    max_tokens: int | None = Field(default=None, gt=0)
    max_completion_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    stop: str | list[str] | None = None
    # 도구 정의 형식은 제공사마다 달라서 여기서는 원형(dict) 그대로 두고 provider 가 변환한다.
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | None = None  # "auto" | "none" | "required" | {...}
    user: str | None = None

    def output_token_limit(self) -> int | None:
        """출력 토큰 상한. 신버전 이름을 우선한다."""
        return self.max_completion_tokens or self.max_tokens

    def wants_stream_usage(self) -> bool:
        return bool(self.stream and self.stream_options and self.stream_options.include_usage)


# ---------------------------------------------------------------------------
# 일반 응답
# ---------------------------------------------------------------------------


class Usage(BaseModel):
    """토큰 사용량. cost.py 와 토큰 지표의 원천."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class Choice(BaseModel):
    index: int = 0
    message: Message  # role 은 assistant
    finish_reason: FinishReason | None = None


class ChatResponse(BaseModel):
    """stream=false 일 때의 응답 본문."""

    id: str = Field(default_factory=_new_id)
    object: Literal["chat.completion"] = "chat.completion"
    created: int = Field(default_factory=_now)
    model: str
    choices: list[Choice]
    # 제공사가 usage 를 안 주는 경우도 있어서 None 허용.
    # None 이면 비용을 0 이 아니라 "알 수 없음"으로 집계해야 한다.
    usage: Usage | None = None


# ---------------------------------------------------------------------------
# 스트리밍 응답 (SSE)
# ---------------------------------------------------------------------------


class DeltaFunctionCall(BaseModel):
    # 스트리밍에서는 name / arguments 가 여러 청크에 나뉘어 온다. 그래서 전부 선택값.
    name: str | None = None
    arguments: str | None = None


class DeltaToolCall(BaseModel):
    index: int  # 같은 index 끼리 이어 붙여서 하나의 tool call 을 만든다
    id: str | None = None
    type: Literal["function"] | None = None
    function: DeltaFunctionCall | None = None


class Delta(BaseModel):
    """이번 청크에서 새로 온 조각. 보통 첫 청크에만 role 이 있다."""

    role: Role | None = None
    content: str | None = None
    tool_calls: list[DeltaToolCall] | None = None


class ChunkChoice(BaseModel):
    index: int = 0
    delta: Delta
    finish_reason: FinishReason | None = None  # 마지막 청크에서만 값이 있다


class ChatChunk(BaseModel):
    """stream=true 일 때 SSE 로 보내는 청크 하나."""

    id: str
    object: Literal["chat.completion.chunk"] = "chat.completion.chunk"
    created: int = Field(default_factory=_now)
    model: str
    # include_usage 일 때 마지막 청크는 choices 가 비어 있고 usage 만 있다.
    choices: list[ChunkChoice] = Field(default_factory=list)
    usage: Usage | None = None

    def to_sse(self) -> str:
        """SSE 한 줄로 직렬화. None 필드는 빼서 OpenAI 응답 모양에 맞춘다."""
        return f"data: {self.model_dump_json(exclude_none=True)}\n\n"


# 스트림 끝 표시. 마지막 청크 뒤에 반드시 보낸다.
SSE_DONE = "data: [DONE]\n\n"


# ---------------------------------------------------------------------------
# 에러 응답
# ---------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    message: str
    # OpenAI 예: invalid_request_error, rate_limit_error, api_error
    type: str
    param: str | None = None
    code: str | None = None


class ErrorResponse(BaseModel):
    """{"error": {...}} 모양. HTTP 상태 코드와 함께 돌려준다."""

    error: ErrorDetail
