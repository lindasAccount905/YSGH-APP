"""LiteLLM adapter: one place where provider-specific wire shapes live.

Only this module imports LiteLLM. Tests inject ``FakeEngine`` instead, so the
catalog/router/credential logic stays testable without network or keys.
"""

from __future__ import annotations

import json
from typing import Protocol, runtime_checkable

from .contracts import ModelReply, ModelRequest, ModelToolCall, ProviderId, Usage
from .credentials import Credential
from .errors import ProviderDown, ProviderTimeout, classify


class EngineError(RuntimeError):
    pass


def _response_cost(response: object, raw_usage: object) -> float:
    """取这一次调用的真实花费（美元）；取不到返回 0.0（= 未知）。

    来源优先级（都是网关自己算的，不在本地另建价格表）：
      1. `response._hidden_params["response_cost"]` —— litellm 的标准位置，
         它由响应头 `x-litellm-response-cost` 或网关本地价格表得出；
      2. `usage.cost` —— 流式响应的最后一个 chunk 直接带 `usage.cost`；
      3. `response_cost` 属性 —— 少数版本放在顶层。
    三条都拿不到就是 0；**0 是"未知"，不是"免费"**（见 contracts.Usage）。
    """
    candidates = []
    hidden = getattr(response, "_hidden_params", None)
    if isinstance(hidden, dict):
        candidates.append(hidden.get("response_cost"))
    candidates.append(getattr(raw_usage, "cost", None))
    candidates.append(getattr(response, "response_cost", None))
    for value in candidates:
        try:
            cost = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if cost >= 0:
            return cost
    return 0.0


@runtime_checkable
class ModelEngine(Protocol):
    def complete(self, profile, request: ModelRequest, credential: Credential) -> ModelReply: ...


class LiteLLMEngine:
    def __init__(self, *, timeout_s: float = 30.0) -> None:
        self._timeout = timeout_s

    def complete(self, profile, request: ModelRequest, credential: Credential) -> ModelReply:
        try:
            import litellm
        except ImportError as exc:  # pragma: no cover - environment guard
            raise ProviderDown("litellm is not installed") from exc

        model = f"openai/{profile.model}" if credential.gateway else profile.litellm_model
        # split_messages puts the trusted prompt outside the tool transcript.
        messages = list(request.messages) or [{"role": "user", "content": request.user}]
        if messages[0].get("role") != "system":
            messages.insert(0, {"role": "system", "content": request.system})
        kwargs: dict = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "timeout": float(request.timeout_s) if request.timeout_s else self._timeout,
            "api_key": credential.api_key,
            "drop_params": True,
        }
        if credential.gateway:
            # Gateway owns model retries. Never retry a whole tool-bearing run.
            kwargs["num_retries"] = 0
        if credential.base_url:
            kwargs["api_base"] = credential.base_url
        if request.tools:
            kwargs["tools"] = list(request.tools)
            kwargs["tool_choice"] = request.tool_choice or "auto"
        if profile.provider is ProviderId.KIMI:
            kwargs["max_completion_tokens"] = request.max_tokens
        else:
            kwargs["max_tokens"] = request.max_tokens
        extra = {**profile.extra_body, **request.extra_body}
        if "response_format" in extra:
            kwargs["response_format"] = extra.pop("response_format")
            kwargs["drop_params"] = False
        if extra:
            kwargs["extra_body"] = extra

        try:
            response = litellm.completion(**kwargs)
        except Exception as exc:  # noqa: BLE001 - provider exceptions are mapped below
            raise classify(exc) from exc

        try:
            choice = response.choices[0]
            message = choice.message
            text = message.content or ""
            raw_calls = getattr(message, "tool_calls", None) or []
            calls = tuple(
                ModelToolCall(
                    name=str(getattr(getattr(call, "function", None), "name", "") or ""),
                    arguments=_json_args(getattr(getattr(call, "function", None), "arguments", "{}")),
                )
                for call in raw_calls
            )
            raw_usage = getattr(response, "usage", None)
            usage = Usage(
                prompt_tokens=int(getattr(raw_usage, "prompt_tokens", 0) or 0),
                completion_tokens=int(getattr(raw_usage, "completion_tokens", 0) or 0),
                total_tokens=int(getattr(raw_usage, "total_tokens", 0) or 0),
                cost_usd=_response_cost(response, raw_usage),
            )
            finish = str(getattr(choice, "finish_reason", "stop") or "stop")
            if finish not in {"stop", "tool_calls", "length"}:
                finish = "tool_calls" if calls else "stop"
            reasoning = (
                getattr(message, "reasoning_content", None)
                or (getattr(message, "model_extra", None) or {}).get("reasoning_content")
                or ""
            )
            return ModelReply(
                text=text,
                tool_calls=calls,
                reasoning_content=str(reasoning or ""),
                finish=finish,  # type: ignore[arg-type]
                usage=usage,
                model=str(getattr(response, "model", profile.model) or profile.model),
                profile_id=profile.id,
            )
        except Exception as exc:  # noqa: BLE001 - malformed provider payload is an honest failure
            raise ProviderDown(f"malformed provider response: {type(exc).__name__}") from exc


class FakeEngine:
    """Scripted engine for contract tests; records calls, never touches network."""

    def __init__(self, replies: list[ModelReply] | None = None, *, error: Exception | None = None) -> None:
        self.replies = list(replies or [])
        self.error = error
        self.calls: list[tuple[str, ModelRequest, Credential]] = []

    def complete(self, profile, request: ModelRequest, credential: Credential) -> ModelReply:
        self.calls.append((profile.id, request, credential))
        if self.error is not None:
            raise self.error
        if self.replies:
            return self.replies.pop(0)
        return ModelReply(text="我在听。", profile_id=profile.id, model=profile.model)


def _json_args(value: object) -> dict:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


__all__ = ["EngineError", "FakeEngine", "LiteLLMEngine", "ModelEngine", "ProviderTimeout"]
