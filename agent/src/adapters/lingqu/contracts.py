"""Lingqu contracts: the only data shapes the model gateway exchanges.

No provider SDK types leak past this module. ``ModelProfile`` is a catalog row;
``ModelRequest`` is one normalized call; ``ModelReply`` is what the rest of
the agent sees after LiteLLM has been adapted back to our own vocabulary.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LingquModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProviderId(StrEnum):
    DEEPSEEK = "deepseek"
    QWEN = "qwen"
    KIMI = "kimi"
    MINIMAX = "minimax"
    GLM = "glm"


class ApiMode(StrEnum):
    OPENAI_CHAT = "openai_chat"
    ANTHROPIC = "anthropic"


class ModelProfile(LingquModel):
    id: str = Field(min_length=3, max_length=100)
    provider: ProviderId
    model: str = Field(min_length=1, max_length=100)
    litellm_model: str = Field(min_length=3, max_length=120)
    base_url: str = ""
    base_url_fallback: str = ""
    api_mode: ApiMode = ApiMode.OPENAI_CHAT
    context_window: int = Field(ge=1024, le=2_000_000)
    max_output: int = Field(ge=256, le=1_000_000)
    capabilities: tuple[str, ...] = ("chat",)
    params: dict[str, Any] = Field(default_factory=dict)
    extra_body: dict[str, Any] = Field(default_factory=dict)
    credential: str = "company_llm"
    source: str = ""
    verified_at: str = ""

    @field_validator("capabilities")
    @classmethod
    def _caps(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        known = {"chat", "tools", "json", "reasoning", "search", "vision"}
        unknown = set(value) - known
        if unknown:
            raise ValueError(f"unknown capabilities: {sorted(unknown)}")
        return value


class ModelToolCall(LingquModel):
    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class Usage(LingquModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    #: 网关算出来的这一次调用花费（美元）。litellm 由响应头
    #: `x-litellm-response-cost` / 本地价格表得出，放在 `_hidden_params.response_cost`。
    #: 拿不到就是 0——**0 表示未知，不表示免费**，调用方不能拿 0 当"没花钱"上报。
    cost_usd: float = 0.0


class ModelRequest(LingquModel):
    # ``chat`` is the main-chain routing key (design v2 §3.3). The other
    # purposes are reserved for the background digest worker.
    purpose: Literal["muse", "librarian_rewrite", "provenance", "sculptor", "digest", "chat"] = "muse"
    system: str = Field(min_length=1, max_length=24000)
    user: str = Field(min_length=1, max_length=8000)
    # OpenAI-style complete conversation. ``engine`` prefers this when present
    # and only falls back to the [system, user] pair for legacy callers.
    messages: tuple[dict[str, Any], ...] = ()
    # OpenAI function schemas produced by ``LingquChatModel.bind_tools``.
    tools: tuple[dict[str, Any], ...] = ()
    tool_choice: Literal["auto", "none", "required"] | None = None
    max_tokens: int = Field(ge=50, le=8192, default=1200)
    temperature: float = Field(ge=0.0, le=2.0, default=0.3)
    #: 本次调用的超时（秒）。由单轮预算的剩余时间传入——没有它，一次模型调用
    #: 可以烧掉整个 run 预算（模型超时 30s > 60s 预算的一半）。
    timeout_s: float | None = Field(default=None, ge=1.0, le=600.0)
    extra_body: dict[str, Any] = Field(default_factory=dict)

    @property
    def tool_schemas(self) -> tuple[dict[str, Any], ...]:
        """Design-v2 name for ``tools``; kept as an alias so old callers still work."""
        return self.tools


class ModelReply(LingquModel):
    text: str
    tool_calls: tuple[ModelToolCall, ...] = ()
    finish: Literal["stop", "tool_calls", "length"] = "stop"
    #: DeepSeek 思考模式下与 content 同级的思维链。
    #: 官方规则：**请求带 tools 时，历史每一轮的 reasoning_content 都必须完整回传**
    #: （即使那轮没真的调工具），漏了就 400。所以它必须一路带到下一次请求。
    reasoning_content: str = ""
    usage: Usage = Field(default_factory=Usage)
    model: str = ""
    profile_id: str = ""


# ---------------------------------------------------------------------------
# Self-held gateway contracts.
#
# These three shapes used to live in ``harness.contracts`` (now deleted) and
# ``LingquGateway`` used to import ``PortError`` from ``ports`` (also deleted).
# Lingqu's only upstream is its own catalog/resolver/engine, so the contracts
# belong here: no other package needs to be restored just to call a model.
# ---------------------------------------------------------------------------


class ToolCall(LingquModel):
    """One tool call returned to the agent.

    Unlike the old harness contract, arguments keep their JSON types. LangChain
    validates tool args against the tool's signature, so stringifying an int or
    a bool (e.g. ``{"limit": "5"}``) would turn a valid call into a 400-style
    tool error on the next turn.
    """

    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMRequest(LingquModel):
    """One model call as seen by ``LingquGateway.complete``."""

    purpose: Literal["muse", "librarian_rewrite", "provenance", "sculptor", "digest", "chat"] = "muse"
    system: str = Field(min_length=1, max_length=24000)
    user: str = Field(min_length=1, max_length=8000)
    messages: tuple[dict[str, Any], ...] = ()
    tools: tuple[str, ...] = ()
    tool_schemas: tuple[dict[str, Any], ...] = ()
    #: 工具选择策略。`none` 用于预算耗尽后的收尾轮（只说话、不许再调工具）。
    tool_choice: Literal["auto", "none", "required"] | None = None
    max_chars: int = Field(ge=50, le=8192, default=1200)
    # Explicit token budget from the LangChain adapter. When omitted the gateway
    # derives one from ``max_chars`` with the tool-aware floor (design v2 §3.3).
    max_tokens: int | None = Field(default=None, ge=50, le=8192)
    temperature: float = Field(ge=0.0, le=2.0, default=0.3)
    #: 本次调用超时（秒）；由单轮预算的剩余时间决定，网关原样传给上游。
    timeout_s: float | None = Field(default=None, ge=1.0, le=600.0)
    extra_body: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(LingquModel):
    """What the gateway hands back to the LangChain adapter."""

    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    finish: Literal["stop", "tool_calls", "length"] = "stop"
    usage: Usage = Field(default_factory=Usage)
    model: str = ""
    profile_id: str = ""


class HealthState(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class Health(LingquModel):
    profile_id: str
    state: HealthState = HealthState.OK
    detail: str = ""
    latency_ms: int | None = None
