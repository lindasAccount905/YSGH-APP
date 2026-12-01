"""LingquGateway: the only entry point business code should use.

It is the single entry point for every model call. One call tries at most one
fallback profile, and only for provider failures; auth/parameter errors are
surfaced as-is. Credentials are resolved per candidate, so a per-provider key
can rescue a company-key profile.

Contracts and port errors are self-held (see ``contracts.py`` / ``errors.py``):
the deleted ``harness`` / ``ports`` packages are not needed to call a model.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Mapping

from .catalog import Catalog, CatalogError, load_catalog
from .contracts import Health, HealthState, LLMRequest, LLMResponse, ModelProfile, ModelReply, ModelRequest, ToolCall
from .credentials import MissingCredential, SecretResolver
from .engine import LiteLLMEngine, ModelEngine

logger = logging.getLogger(__name__)
from .errors import LingquError, PortError, PortTimeout, PortUnavailable, ProviderTimeout, should_fallback
from .router import Route, RoutingPolicy
from .telemetry import Telemetry

# 拍板：降级矩阵里“429 → 恰好 1 次 fallback”。The catalog may list a longer
# chain for other purposes, but a single call never hops more than once.
MAX_FALLBACKS = 1


class LingquGateway:
    def __init__(
        self,
        *,
        catalog: Catalog | None = None,
        resolver: SecretResolver | None = None,
        engine: ModelEngine | None = None,
        policy: RoutingPolicy | None = None,
        telemetry: Telemetry | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._env = dict(os.environ if env is None else env)
        self._catalog = catalog or load_catalog(self._env.get("LINGQU_CATALOG_PATH"))
        self._resolver = resolver or SecretResolver(self._env)
        self._engine = engine or LiteLLMEngine(timeout_s=float(self._env.get("LINGQU_TIMEOUT_S", "30") or 30))
        self._policy = policy or RoutingPolicy(self._catalog, self._env)
        self.telemetry = telemetry or Telemetry()
        self._active = self._env.get("LINGQU_DEFAULT_PROFILE") or self._catalog.default_profile
        if not self._catalog.has(self._active):
            raise CatalogError(f"active profile not in catalog: {self._active}")

    @property
    def catalog(self) -> Catalog:
        return self._catalog

    def active(self) -> ModelProfile:
        return self._catalog.get(self._active)

    def set_active(self, profile_id: str) -> ModelProfile:
        profile = self._catalog.get(profile_id)
        self._active = profile.id
        return profile

    def profiles(self) -> list[ModelProfile]:
        return self._catalog.profiles()

    def route(self, purpose: str) -> Route:
        return self._policy.route(purpose)

    def complete(self, request: LLMRequest) -> LLMResponse:
        route = self._policy.route(request.purpose)
        # Hard cap: 429/5xx/timeout may move to at most one other profile.
        # 400/401/403 never call ``should_fallback`` true, so they stop here.
        candidates = route.candidates[: MAX_FALLBACKS + 1]
        last_error: LingquError | MissingCredential | None = None
        for index, profile in enumerate(candidates):
            try:
                credential = self._resolver.resolve(profile)
            except MissingCredential as exc:
                last_error = exc
                self.telemetry.record(
                    profile_id=profile.id,
                    purpose=request.purpose,
                    status="missing_credential",
                    latency_ms=0,
                    error_kind="missing_credential",
                    fallback_index=index,
                )
                continue
            # ``LLMRequest.max_chars`` caps reply characters (Muse asks for
            # 400..1200), but reasoning models spend that budget on hidden
            # reasoning *before* emitting any content. Measured on DeepSeek
            # V4.1 with the 5 read tools attached: max_tokens=256 returned
            # content_len=0 (all 256 tokens went to reasoning), 400 was cut
            # at finish=length with 147 chars, 800 was clean.
            #
            # So the floor depends on whether schemas are attached: a bare
            # call needs little; a tool-bearing call needs room for the
            # reasoning pass plus the answer. The LangChain adapter passes an
            # explicit budget (``AGENT_LLM_MAX_TOKENS``) which we still floor
            # when tools are bound — otherwise a 256-token tool turn is empty.
            has_tools = bool(request.tool_schemas or request.tools)
            budget = request.max_tokens if request.max_tokens is not None else request.max_chars
            model_request = ModelRequest(
                purpose=request.purpose,
                system=request.system,
                user=request.user,
                messages=request.messages,
                tools=request.tool_schemas,
                tool_choice=request.tool_choice,
                max_tokens=min(max(budget, 1024 if has_tools else 256), 4096),
                temperature=request.temperature,
                # 预算剩余时间必须一路传到 HTTP 客户端，否则"deadline 单调递减"
                # 只到网关就断了，上游仍按自己的 60s 慢慢跑。
                timeout_s=request.timeout_s,
                extra_body=request.extra_body,
            )
            started = time.monotonic()
            try:
                # **这里不重试**。理由（对账 LangGraph 容错文档 + 分布式重试共识）：
                #   ① 重试只能发生在一层——网关（LiteLLM router）已配 num_retries，
                #      两层叠加会把一次失败放大成 N×M 次（retry amplification）；
                #   ② 之前那个"错误文本包含 reasoning_content 就重发"靠**字符串匹配**判断，
                #      属于反模式；该 400 的根因（历史轮次未回传 reasoning_content）
                #      已在 split_messages 修掉，确定性错误本就不该重试；
                #   ③ 重试要配退避+抖动+预算，这些交给网关统一做。
                reply = self._engine.complete(profile, model_request, credential)
            except Exception as exc:  # noqa: BLE001 - normalized below
                error = exc if isinstance(exc, LingquError) else _classify_unknown(exc)
                last_error = error
                self.telemetry.record(
                    profile_id=profile.id,
                    purpose=request.purpose,
                    status="error",
                    latency_ms=int((time.monotonic() - started) * 1000),
                    error_kind=error.kind,
                    fallback_index=index,
                )
                if os.getenv("AGENT_DEBUG_LLM_BODY") == "1":
                    # 只在上游 4xx/5xx 时打印，且截断：用于定位"报文里到底缺了什么"
                    logger.warning(
                        "llm_request_failed kind=%s extra_body=%s messages=%s",
                        error.kind,
                        json.dumps(model_request.extra_body, ensure_ascii=False)[:300],
                        json.dumps(list(model_request.messages), ensure_ascii=False)[:2000],
                    )
                if should_fallback(error) and index < len(candidates) - 1:
                    continue
                raise _to_port_error(error) from error
            self.telemetry.record(
                profile_id=profile.id,
                purpose=request.purpose,
                status="ok",
                latency_ms=int((time.monotonic() - started) * 1000),
                usage=reply.usage,
                fallback_index=index,
            )
            return _to_llm_response(reply)
        if isinstance(last_error, MissingCredential):
            raise PortUnavailable("llm", str(last_error))
        if isinstance(last_error, LingquError):
            raise _to_port_error(last_error)
        raise PortUnavailable("llm", "no usable model profile")

    def probe(self, profile_id: str | None = None, *, timeout_s: float = 30.0) -> Health:
        profile = self._catalog.get(profile_id or self._active)
        started = time.monotonic()
        try:
            credential = self._resolver.resolve(profile)
        except MissingCredential as exc:
            return Health(profile_id=profile.id, state=HealthState.UNAVAILABLE, detail=str(exc))
        request = ModelRequest(
            purpose="muse",
            system="你是模型连通性探针，只回复 OK。",
            user="回复 OK",
            max_tokens=256,
            temperature=0.0,
        )
        try:
            reply = self._engine.complete(profile, request, credential)
        except LingquError as exc:
            return Health(
                profile_id=profile.id,
                state=HealthState.DEGRADED,
                detail=f"{exc.kind}: {exc.detail}",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return Health(
                profile_id=profile.id,
                state=HealthState.DEGRADED,
                detail=f"probe failed: {type(exc).__name__}",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        return Health(
            profile_id=profile.id,
            state=HealthState.OK,
            detail=reply.text[:80],
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    def doctor(self) -> list[dict[str, str]]:
        return [self._resolver.describe(profile) for profile in self._catalog.profiles()]


def _classify_unknown(exc: Exception) -> LingquError:
    from .errors import classify

    return classify(exc)


def _to_port_error(error: LingquError) -> PortError:
    if isinstance(error, ProviderTimeout):
        return PortTimeout("llm", f"{error.kind}: {error.detail}")
    return PortUnavailable("llm", f"{error.kind}: {error.detail}")


def _to_llm_response(reply: ModelReply) -> LLMResponse:
    # Argument values keep their JSON types: LangChain validates them against
    # the tool's pydantic signature on the next turn.
    calls = tuple(ToolCall(name=call.name, arguments=call.arguments) for call in reply.tool_calls)
    return LLMResponse(
        text=reply.text,
        tool_calls=calls,
        finish=reply.finish,
        usage=reply.usage,
        model=reply.model,
        profile_id=reply.profile_id,
    )
