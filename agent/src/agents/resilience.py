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
from types import SimpleNamespace

from tenacity import Retrying, retry_if_result, stop_after_attempt, wait_random_exponential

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

#: 熔断状态：key（用户:工具）→ [open_until, 连续失败数, 是否正在半开探测]
_OPEN: dict[str, list] = {}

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


def _key(tool: str) -> str:
    """熔断键 = 用户 + 工具。

    2026-12-02 修：原来只用工具名做键 ⇒ 一个用户的数据库错误会把**所有用户**
    的同一个工具一起熔断（多人共用进程）。Keying by user is the minimum.
    """
    try:
        from agents.run_budget import _current_user

        return f"{_current_user()}:{tool}"
    except Exception:  # noqa: BLE001
        return tool


def circuit_open(tool: str) -> bool:
    """是否处于打开态。过了冷却期则放行**一次**探测（half-open）。"""
    key = _key(tool)
    item = _OPEN.get(key)
    if not item:
        return False
    open_until, fails, probing = item
    now = time.monotonic()
    if now < open_until:
        return True
    if probing:
        # 已经有一个探测在飞：别把整个后端再打一遍
        return True
    item[2] = True  # 放行这一次，让调用方去试探
    log_event("tool_circuit_half_open", level=logging.INFO, tool=tool, fails=fails)
    return False


def note_failure(tool: str, kind: str = "transient") -> None:
    """记一次失败。只有**瞬时类**才计入熔断：403/422 重试一万次也没用。"""
    if kind != "transient":
        return
    key = _key(tool)
    item = _OPEN.get(key)
    if not item:
        item = [0.0, 0, False]
    fails = item[1] + 1
    if item[2] or fails >= BREAK_AFTER:
        # 半开探测失败 → 立刻重新打开，冷却时间重新计
        _OPEN[key] = [time.monotonic() + BREAK_SECONDS, fails, False]
        log_event("tool_circuit_open", level=logging.WARNING, tool=tool, fails=fails)
    else:
        _OPEN[key] = [0.0, fails, False]


def note_success(tool: str) -> None:
    _OPEN.pop(_key(tool), None)


def reset() -> None:
    """测试用。"""
    _OPEN.clear()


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
    if circuit_open(tool):
        raise CircuitOpen(tool)

    from agents.run_budget import FAIL_TRANSIENT, classify_failure

    def invoke_once():
        try:
            result, timed_out = _invoke(handler, request, timeout_s)
        except Exception as exc:
            return None, f"{type(exc).__name__}: {exc}"
        if timed_out:
            return None, f"TimeoutError: {tool} exceeded {timeout_s:.1f}s"
        text = str(getattr(result, "content", result) or "")
        failed = "Error invoking tool" in text or "操作遇到问题" in text
        return result, text if failed else ""

    def transient(outcome):
        error = outcome[1]
        return bool(
            retryable
            and error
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
    result, error = policy(invoke_once)
    attempts = policy.statistics["attempt_number"]
    if not error:
        note_success(tool)
        return result, attempts, ""
    kind = classify_failure(error)
    note_failure(tool, kind)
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
