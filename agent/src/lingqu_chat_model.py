"""LangChain ``BaseChatModel`` adapter for the Lingqu model gateway.

Lingqu's ``LingquGateway.complete()`` is a one-shot contract: (system, user,
tool schemas) in, (text, tool calls, finish) out. ``create_agent`` instead needs
a chat model that understands a full ``BaseMessage`` sequence, ``bind_tools``,
``_generate`` and ``_stream``. This module is the *only* translation layer
between those two worlds; it does not retry, fall back or execute tools — the
gateway owns routing/fallback and LangGraph owns the tool loop.

Design decisions
----------------
* ``_llm_type = "lingqu"`` so telemetry and logs can tell it apart from the
  direct ``ChatOpenAI`` channel.
* Tool-call ids are ``call_<uuid4hex>`` and freshly generated on every call.
  They end up in the PostgreSQL checkpointer and are later matched by
  ``agents.agent.heal_dangling_tool_calls``; a reused id would silently pair a
  new call with an old ToolMessage.
* ``_stream`` performs the *same* single gateway call as ``_generate`` and
  emits exactly one chunk with the whole reply (拍板 §32.4). We never pretend
  to stream tokens: the gateway has no streaming engine this round.
* Lingqu packages are imported lazily via ``importlib`` so (a) importing this
  module never pulls in litellm and its model-cost map fetch, and (b) the
  architecture guard that still blacklists the legacy ``adapters`` package
  top-level stays green. ``adapters/lingqu`` is the one sanctioned exception.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from collections.abc import Iterator, Sequence
from functools import lru_cache
from importlib import import_module
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ConfigDict, Field

logger = logging.getLogger("yishu.agent.lingqu_model")

DEFAULT_SYSTEM = "你是忆光，一位温暖、细腻的个人AI记忆助手。"
# ``ModelRequest.user`` has min_length=1. A tool-only continuation has no human
# turn in the wire array, so give the legacy field a harmless non-empty value.
CONTINUATION_USER = "（继续上一轮）"
DEFAULT_MAX_TOKENS = 2048
DEFAULT_TEMPERATURE = 0.7


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def backend_name() -> str:
    """Configured model channel: ``lingqu`` (default) or ``direct``."""
    return (os.getenv("AGENT_LLM_BACKEND") or "lingqu").strip().lower()


@lru_cache(maxsize=1)
def get_gateway() -> Any:
    """Process-wide gateway singleton; catalog/env are read on first use only."""
    gateway_cls = import_module("adapters.lingqu.gateway").LingquGateway
    return gateway_cls()


def reset_gateway_cache() -> None:
    """Drop the cached gateway (e.g. after changing LINGQU_* env in a test)."""
    get_gateway.cache_clear()


def active_model_info() -> dict[str, str]:
    """Safe-to-log model identity for startup logs and ``/health``.

    Never includes credentials or prompts. Failures degrade to explicit
    markers rather than raising: a broken catalog must not take down /health.
    """
    backend = backend_name()
    if backend == "direct":
        return {
            "llm_backend": "direct",
            "llm_profile": "",
            "model": (os.getenv("AGENT_LLM_MODEL") or "qwen3.8-flash").strip(),
        }
    try:
        profile = get_gateway().active()
        return {
            "llm_backend": "lingqu",
            "llm_profile": profile.id,
            "model": profile.model,
        }
    except Exception as exc:  # noqa: BLE001 - health endpoint must stay alive
        logger.warning("读取 Lingqu active profile 失败: %s", type(exc).__name__)
        return {
            "llm_backend": "lingqu",
            "llm_profile": "unavailable",
            "model": (os.getenv("AGENT_LLM_MODEL") or "qwen3.8-flash").strip(),
        }


def build_model(*, purpose: str = "chat") -> Any:
    """The *only* model decision point (design v2 §3.5).

    ``lingqu`` (default) returns :class:`LingquChatModel`; ``direct`` delegates
    to the retained ``llm_provider.build_chat_model`` backup channel. Unknown
    values fail loudly instead of silently picking a channel.
    """
    backend = backend_name()
    if backend == "direct":
        from llm_provider import build_chat_model

        return build_chat_model()
    if backend != "lingqu":
        raise ValueError(f"AGENT_LLM_BACKEND 必须是 lingqu 或 direct，当前为 {backend!r}")
    return LingquChatModel(gateway=get_gateway(), purpose=purpose)


def _content_text(content: Any) -> str:
    """Flatten LangChain's str-or-block content into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return str(content)


def split_messages(messages: Sequence[BaseMessage]) -> tuple[str, list[dict[str, Any]]]:
    """Translate LangChain messages into Lingqu's (system, wire messages).

    Order is preserved: system prompts are folded into one string, every other
    message becomes one OpenAI-style dict. Assistant tool calls keep their ids
    so the provider can correlate the following ``role=tool`` messages.
    """
    system_parts: list[str] = []
    wire: list[dict[str, Any]] = []
    for message in messages:
        text = _content_text(getattr(message, "content", ""))
        if isinstance(message, SystemMessage):
            if text:
                system_parts.append(text)
            continue
        if isinstance(message, ToolMessage):
            wire.append(
                {
                    "role": "tool",
                    "content": text,
                    "tool_call_id": getattr(message, "tool_call_id", "") or "",
                }
            )
            continue
        role = getattr(message, "type", None)
        if role == "human":
            wire.append({"role": "user", "content": text})
        elif role == "ai":
            item: dict[str, Any] = {"role": "assistant", "content": text}
            calls = getattr(message, "tool_calls", None) or []
            # DeepSeek 官方规则（guides/thinking_mode）：请求带 tools 时，历史每一轮的
            # reasoning_content 都必须完整回传，**即使该轮没有实际调用工具**；漏了 API 直接 400。
            # 参考实现：Qwen Code #3729 / Continue #12360 都是"给所有带 tool_calls 的
            # assistant 消息补 reasoning_content，没有就补空字符串"。
            if calls:
                reasoning = (getattr(message, "additional_kwargs", None) or {}).get("reasoning_content")
                item["reasoning_content"] = str(reasoning or "")
            if calls:
                normalized: list[dict[str, Any]] = []
                for call in calls:
                    if not isinstance(call, dict):
                        continue
                    function = call.get("function") if isinstance(call.get("function"), dict) else {}
                    name = str(call.get("name") or function.get("name") or "")
                    raw_args = call.get("args", function.get("arguments", {}))
                    if isinstance(raw_args, str):
                        try:
                            args = json.loads(raw_args)
                        except json.JSONDecodeError:
                            args = {}
                    else:
                        args = raw_args if isinstance(raw_args, dict) else {}
                    normalized.append(
                        {
                            "id": str(call.get("id") or ""),
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(args, ensure_ascii=False),
                            },
                        }
                    )
                if normalized:
                    item["tool_calls"] = normalized
            wire.append(item)
        elif isinstance(role, str):
            # ChatMessage and future roles: keep them rather than silently drop.
            wire.append({"role": role, "content": text})
    return ("\n\n".join(part for part in system_parts if part) or DEFAULT_SYSTEM), wire


class LingquChatModel(BaseChatModel):
    """Translate LangChain model calls into Lingqu gateway calls."""

    gateway: Any = Field(default=None, exclude=True)
    purpose: str = "chat"
    bound_tools: tuple[dict[str, Any], ...] = Field(default_factory=tuple)
    tool_choice: Any = None
    response_format: dict[str, Any] | None = None
    model_config = ConfigDict(arbitrary_types_allowed=True)

    @property
    def _llm_type(self) -> str:
        return "lingqu"

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,  # noqa: ARG002 - accepted for BaseChatModel compatibility
    ) -> LingquChatModel:
        """Bind OpenAI function schemas; returns a copy, never mutates self."""
        schemas: list[dict[str, Any]] = []
        for tool in tools or ():
            if isinstance(tool, dict):
                schema = (
                    tool
                    if tool.get("type") == "function" and isinstance(tool.get("function"), dict)
                    else convert_to_openai_tool(tool)  # type: ignore[arg-type]
                )
            else:
                schema = convert_to_openai_tool(tool)
            schemas.append(schema)
        return self.model_copy(
            update={
                "bound_tools": tuple(schemas),
                "tool_choice": tool_choice,
                "response_format": kwargs.get("response_format"),
            }
        )

    def _call_gateway(
        self,
        messages: Sequence[BaseMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        extra_body: dict[str, Any] | None = None,
        timeout_s: float | None = None,
    ) -> Any:
        system, wire = split_messages(messages)
        user = ""
        for item in wire:
            if item.get("role") == "user" and item.get("content"):
                user = _content_text(item["content"])
                break

        body: dict[str, Any] = dict(extra_body or {})
        if self.response_format:
            body["response_format"] = self.response_format
        if "AGENT_ENABLE_THINKING" in os.environ and "enable_thinking" not in body:
            body["enable_thinking"] = _env_bool("AGENT_ENABLE_THINKING", True)

        request_cls = import_module("adapters.lingqu.contracts").LLMRequest
        request = request_cls(
            purpose=self.purpose,  # type: ignore[arg-type]
            system=system,
            user=(user or CONTINUATION_USER)[:8000],
            messages=tuple(wire),
            tool_schemas=self.bound_tools,
            tool_choice=self.tool_choice,
            max_tokens=max_tokens if max_tokens is not None else _env_int("AGENT_LLM_MAX_TOKENS", DEFAULT_MAX_TOKENS),
            timeout_s=timeout_s,
            temperature=(
                temperature if temperature is not None else _env_float("AGENT_LLM_TEMPERATURE", DEFAULT_TEMPERATURE)
            ),
            extra_body=body,
        )
        gateway = self.gateway or get_gateway()
        return gateway.complete(request)

    @staticmethod
    def _new_tool_calls(reply: Any) -> list[dict[str, Any]]:
        """Build LangChain tool_calls with a fresh, checkpointer-safe id."""
        return [
            {
                "name": call.name,
                "args": dict(call.arguments),
                "id": f"call_{uuid.uuid4().hex}",
                "type": "tool_call",
            }
            for call in reply.tool_calls
        ]

    @staticmethod
    def _usage_metadata(reply: Any) -> dict[str, int] | None:
        """把网关的 usage 翻成 LangChain 的 `usage_metadata`。

        为什么必须在这里翻（2026-12-02）：网关一直都有返回 usage（非流式在
        `response.usage`，流式在 `chunk.usage`），但这一层只拷贝了文本与工具调用，
        usage 被丢在外面 ⇒ 上层 `extract_usage` 永远拿到 0 ⇒ H-01 的 token 预算
        与 H-09 的成本指标被误判成"网关不给"。
        """
        usage = getattr(reply, "usage", None)
        if usage is None:
            return None
        total = int(getattr(usage, "total_tokens", 0) or 0)
        if total <= 0:
            return None
        return {
            "input_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
            "output_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
            "total_tokens": total,
        }

    @staticmethod
    def _cost_usd(reply: Any) -> float:
        """网关算的花费（美元）。0 = 未知，不是免费。"""
        usage = getattr(reply, "usage", None)
        try:
            return float(getattr(usage, "cost_usd", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _note_length_cut(reply: Any) -> None:
        if getattr(reply, "finish", "") != "length":
            return
        try:
            from yishu.observability import log_event

            log_event("lingqu_length_cut", profile=getattr(reply, "profile_id", ""), purpose="chat")
        except Exception as exc:  # noqa: BLE001 - observability must not fail the turn
            logger.warning("lingqu_length_cut 埋点失败: %s", type(exc).__name__)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,  # noqa: ARG002 - gateway owns stopping
        run_manager: CallbackManagerForLLMRun | None = None,  # noqa: ARG002
        **kwargs: Any,
    ) -> ChatResult:
        reply = self._call_gateway(
            messages,
            max_tokens=kwargs.get("max_tokens"),
            temperature=kwargs.get("temperature"),
            extra_body=kwargs.get("extra_body"),
            # 预算剩余时间由 middleware 通过 model_settings["timeout"] 绑定下来
            timeout_s=kwargs.get("timeout"),
        )
        self._note_length_cut(reply)
        message = AIMessage(
            content=reply.text,
            tool_calls=self._new_tool_calls(reply),
            usage_metadata=self._usage_metadata(reply),
            additional_kwargs=(
                {"reasoning_content": reply.reasoning_content} if getattr(reply, "reasoning_content", "") else {}
            ),
            response_metadata={
                "profile_id": getattr(reply, "profile_id", ""),
                "model": getattr(reply, "model", ""),
                "finish": reply.finish,
                "cost_usd": self._cost_usd(reply),
            },
        )
        return ChatResult(
            generations=[ChatGeneration(message=message)],
            llm_output={
                "model": getattr(reply, "model", ""),
                "finish": reply.finish,
                "token_usage": self._usage_metadata(reply) or {},
                "cost_usd": self._cost_usd(reply),
            },
        )

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,  # noqa: ARG002
        run_manager: CallbackManagerForLLMRun | None = None,  # noqa: ARG002
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        """One gateway call, one chunk — no fabricated token deltas (§32.4)."""
        reply = self._call_gateway(
            messages,
            max_tokens=kwargs.get("max_tokens"),
            temperature=kwargs.get("temperature"),
            extra_body=kwargs.get("extra_body"),
            timeout_s=kwargs.get("timeout"),
        )
        self._note_length_cut(reply)
        calls = self._new_tool_calls(reply)
        chunk = AIMessageChunk(
            content=reply.text,
            usage_metadata=self._usage_metadata(reply),
            tool_call_chunks=[
                {
                    "name": call["name"],
                    "args": json.dumps(call["args"], ensure_ascii=False),
                    "id": call["id"],
                    "index": index,
                    "type": "tool_call_chunk",
                }
                for index, call in enumerate(calls)
            ],
            response_metadata={
                "profile_id": getattr(reply, "profile_id", ""),
                "model": getattr(reply, "model", ""),
                "finish": reply.finish,
                "cost_usd": self._cost_usd(reply),
            },
        )
        yield ChatGenerationChunk(message=chunk)


__all__ = [
    "LingquChatModel",
    "active_model_info",
    "backend_name",
    "build_model",
    "get_gateway",
    "reset_gateway_cache",
    "split_messages",
]
