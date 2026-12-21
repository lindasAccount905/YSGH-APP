"""工具层的重试、退避与熔断（任务书 03 · H-07 的对齐）。

为什么需要这一层
----------------
业界对"失败重试"的共识很明确（AWS Builders' Library / Google SRE）：

1. **只重试瞬时错误**（429 / 503 / 超时 / 连接重置），永久错误（401/403/404/参数错）不重试；
2. 重试必须配 **指数退避 + 抖动**，否则所有客户端同频重试会打出惊群；
3. 要有 **上限与总时长**，并**尊重 Retry-After**；
4. 持续失败要 **熔断**，别把下游和自己一起拖死。

我们原来的做法是：工具失败 → 直接抛给模型 → 模型自己决定要不要再试。
这等于把重试策略交给了最不擅长它的那一方（模型不知道 503 该等多久，
也不知道 403 重试一百次也没用），而且模型重试没有退避，纯硬撞。

这一层只做**工具侧**的事：读类工具在瞬时失败时自动退避重试；
写类工具**绝不自动重试**（有副作用）；连续失败打开熔断。
"""

from __future__ import annotations

import logging
import re
import time
from functools import lru_cache
from types import SimpleNamespace

import pybreaker
from tenacity import Retrying, retry_if_result, stop_after_attempt, stop_before_delay, wait_random_exponential

from yishu.observability import log_event

logger = logging.getLogger("yishu.agent.resilience")

#: 读类工具：结果可重新获取，因此**可以**自动重试；写类一律不重试（副作用）
READ_TOOLS = frozenset(
    {
        "search_memories",
        "get_recent_memories",
        "get_memory_stats",
        "search_knowledge_collections",
        "get_knowledge_summary",
        "search_favorites",
        "list_recent_events",
        "list_persons",
        "find_file",
        "fetch_url_content",
        "export_knowledge_collections",
    }
)

#: 最多额外重试几次（总尝试 = 1 + 2）
MAX_RETRY = 2
#: 退避基数与上限（秒）。0.2 → 0.4 →（封顶 2.0）
BASE_DELAY = 0.2
MAX_DELAY = 2.0
#: 服务端 Retry-After 的真实上限（秒）。超过它**不睡、直接放弃重试**：
#: 睡 30 秒等于把单轮 60 秒预算烧掉一半，用户只会看到一个迟到的失败。
MAX_RETRY_AFTER = 30.0
#: 单次退避最多睡多久；超过就不重试（把"要等多久"如实告诉模型）
MAX_SLEEP = 2.0
#: 熔断：同一工具连续失败多少次后打开、打开多久（秒）
BREAK_AFTER = 3
BREAK_SECONDS = 60.0

_RETRY_AFTER = re.compile(r"retry[-_ ]after[^0-9]{0,8}(\d{1,3})", re.I)


def _retry_after_seconds(text: str) -> float | None:
    m = _RETRY_AFTER.search(text or "")
    if not m:
        return None
    try:
        return min(float(m.group(1)), MAX_RETRY_AFTER)
    except ValueError:
        return None


def backoff_delay(attempt: int, retry_after: str = "") -> float:
    """第 attempt 次失败后的等待：指数 + 全抖动；有 Retry-After 就用它（并封顶）。"""
    hinted = _retry_after_seconds(retry_after)
    if hinted is not None:
        return hinted
    return wait_random_exponential(multiplier=BASE_DELAY, max=MAX_DELAY)(SimpleNamespace(attempt_number=attempt))


class _TransientFailure(Exception):
    """Translate a returned tool error into a failure visible to PyBreaker."""


class _CircuitLog(pybreaker.CircuitBreakerListener):
    def state_change(self, cb, old_state, new_state):
        log_event("tool_circuit_" + new_state.name.replace("-", "_"), tool=cb.name, fails=cb.fail_counter)


@lru_cache(maxsize=4096)
def _breaker(user_id: str, tool: str) -> pybreaker.CircuitBreaker:
    """One bounded cache entry per user/tool. Never send the user ID to logs."""
    return pybreaker.CircuitBreaker(
        name=tool,
        fail_max=BREAK_AFTER,
        reset_timeout=BREAK_SECONDS,
        throw_new_error_on_trip=False,
        listeners=[_CircuitLog()],
        exclude=[lambda exc: not isinstance(exc, _TransientFailure)],
    )


def reset() -> None:
    _breaker.cache_clear()


def _invoke(handler, request, timeout_s: float | None):
    """执行一次 handler；给了 timeout_s 就**硬等这么久**（线程无法强杀，只能不再等）。"""
    if not timeout_s or timeout_s <= 0:
        return handler(request), False
    import concurrent.futures
    import contextvars

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    # ⚠️ 线程池**不继承 ContextVar**：直接 submit 会让工具在"没有 user_id"的
    # 上下文里跑（实测 save_memory 全部 PermissionError、记忆一条没存）。
    # 必须把当前上下文复制进工作线程——与 LangGraph 线程池那个坑同源。
    ctx = contextvars.copy_context()
    future = pool.submit(ctx.run, handler, request)
    try:
        return future.result(timeout=timeout_s), False
    except concurrent.futures.TimeoutError:
        # 工具多半是 HTTP，client 自己有 timeout；这里只兜"完全没设超时"的工具
        future.cancel()
        return None, True
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def call(tool: str, handler, request, *, retryable: bool, timeout_s: float | None = None):
    """执行一次工具调用，必要时退避重试。

    `retryable` 由调用方按"读写"决定：**写操作一律 False**（副作用不能重放）。
    返回 (result, attempts, last_error_text)。
    """
    from agents.run_budget import FAIL_TRANSIENT, _current_user, classify_failure

    # PyBreaker serializes calls for one user/tool. Include the time spent waiting
    # for its lock and Tenacity backoff in this tool's total time budget.
    deadline = time.monotonic() + timeout_s if timeout_s is not None else None
    retryable = retryable and tool in READ_TOOLS

    def invoke_once():
        remaining = None if deadline is None else deadline - time.monotonic()
        if remaining is not None and remaining <= 0:
            return None, f"TimeoutError: {tool} deadline exceeded"
        try:
            result, timed_out = _invoke(handler, request, remaining)
        except Exception as exc:
            return None, f"{type(exc).__name__}: {exc}"
        if timed_out:
            return None, f"TimeoutError: {tool} exceeded {timeout_s:.1f}s"
        text = str(getattr(result, "content", result) or "")
        if getattr(result, "status", None) == "error":
            return result, text or "ToolMessage error"
        failed = "Error invoking tool" in text or "操作遇到问题" in text
        return result, text if failed else ""

    def transient(outcome):
        error = outcome[1]
        return bool(
            retryable
            and error
            and (deadline is None or time.monotonic() < deadline)
            and classify_failure(error) == FAIL_TRANSIENT
            and (_retry_after_seconds(error) or 0) <= MAX_SLEEP
        )

    policy = Retrying(
        retry=retry_if_result(transient),
        stop=stop_after_attempt(1 + MAX_RETRY),
        wait=lambda state: backoff_delay(state.attempt_number, state.outcome.result()[1]),
        before_sleep=lambda state: log_event(
            "tool_retry",
            level=logging.INFO,
            tool=tool,
            attempt=state.attempt_number,
            kind=FAIL_TRANSIENT,
            delay_ms=int(state.upcoming_sleep * 1000),
        ),
        retry_error_callback=lambda state: state.outcome.result(),
    )

    def run_with_retries():
        if deadline is not None:
            policy.stop |= stop_before_delay(max(0, deadline - time.monotonic()))
        result, error = policy(invoke_once)
        if error and classify_failure(error) == FAIL_TRANSIENT:
            raise _TransientFailure(result, error)
        return result, error

    # Count one logical operation, even if Tenacity made multiple attempts.
    try:
        result, error = _breaker(_current_user(), tool).call(run_with_retries)
    except pybreaker.CircuitBreakerError as exc:
        raise CircuitOpen(tool) from exc
    except _TransientFailure as exc:
        result, error = exc.args
    attempts = policy.statistics["attempt_number"]
    if not error:
        return result, attempts, ""
    kind = classify_failure(error)
    log_event(
        "tool_retry_give_up",
        level=logging.WARNING,
        tool=tool,
        attempts=attempts,
        kind=kind,
        retryable=retryable,
        wait_hint_s=int(_retry_after_seconds(error) or 0),
    )
    if result is None:
        raise RuntimeError(error) from None
    return result, attempts, error


class CircuitOpen(RuntimeError):
    """熔断中：这一轮别再碰这个工具。"""

    def __init__(self, tool: str) -> None:
        super().__init__(f"{tool} 连续失败已熔断，稍后再试")
        self.tool = tool
