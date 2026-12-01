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
import random
import re
import time

from yishu.observability import log_event

logger = logging.getLogger("yishu.agent.resilience")

#: 读类工具：结果可重新获取，因此**可以**自动重试；写类一律不重试（副作用）
READ_TOOLS = frozenset({
    "search_memories", "get_recent_memories", "get_memory_stats",
    "search_knowledge_collections", "get_knowledge_summary", "search_favorites",
    "list_recent_events", "list_persons", "find_file", "fetch_url_content",
    "export_knowledge_collections",
})

#: 最多额外重试几次（总尝试 = 1 + 2）
MAX_RETRY = 2
#: 退避基数与上限（秒）。0.2 → 0.4 →（封顶 1.0）
BASE_DELAY = 0.2
MAX_DELAY = 1.0
#: 熔断：同一工具连续失败多少次后打开、打开多久（秒）
BREAK_AFTER = 3
BREAK_SECONDS = 60.0

_OPEN: dict[str, tuple[float, int]] = {}   # tool → (open_until, consecutive_failures)

_RETRY_AFTER = re.compile(r"retry[-_ ]after[^0-9]{0,8}(\d{1,3})", re.I)


def _retry_after_seconds(text: str) -> float | None:
    m = _RETRY_AFTER.search(text or "")
    if not m:
        return None
    try:
        return min(float(m.group(1)), MAX_DELAY)
    except ValueError:
        return None


def backoff_delay(attempt: int, retry_after: str = "") -> float:
    """第 attempt 次失败后的等待：指数 + 全抖动；有 Retry-After 就用它（并封顶）。"""
    hinted = _retry_after_seconds(retry_after)
    if hinted is not None:
        return hinted
    ceiling = min(MAX_DELAY, BASE_DELAY * (2 ** (attempt - 1)))
    return random.uniform(0.0, ceiling)      # full jitter：AWS 推荐的最简形式


def circuit_open(tool: str) -> bool:
    item = _OPEN.get(tool)
    return bool(item and time.monotonic() < item[0])


def note_failure(tool: str) -> None:
    _, fails = _OPEN.get(tool, (0.0, 0))
    fails += 1
    if fails >= BREAK_AFTER:
        _OPEN[tool] = (time.monotonic() + BREAK_SECONDS, fails)
        log_event("tool_circuit_open", level=logging.WARNING, tool=tool, fails=fails)
    else:
        _OPEN[tool] = (0.0, fails)


def note_success(tool: str) -> None:
    _OPEN.pop(tool, None)


def reset() -> None:
    """测试用。"""
    _OPEN.clear()


def call(tool: str, handler, request, *, retryable: bool):
    """执行一次工具调用，必要时退避重试。

    `retryable` 由调用方按"读写"决定：**写操作一律 False**（副作用不能重放）。
    返回 (result, attempts, last_error_text)。
    """
    if circuit_open(tool):
        raise CircuitOpen(tool)

    attempts = 0
    last_err = ""
    while True:
        attempts += 1
        try:
            result = handler(request)
        except Exception as exc:  # noqa: BLE001 —— 与中间件同口径：异常转失败
            last_err = f"{type(exc).__name__}: {exc}"
            result = None
        else:
            text = str(getattr(result, "content", result) or "")
            if "Error invoking tool" not in text and "操作遇到问题" not in text:
                note_success(tool)
                return result, attempts, ""

        # 到这里的都是失败
        from agents.run_budget import FAIL_TRANSIENT, classify_failure

        kind = classify_failure(last_err or str(getattr(result, "content", "")))
        can_retry = retryable and kind == FAIL_TRANSIENT and attempts <= MAX_RETRY
        if not can_retry:
            note_failure(tool)
            log_event(
                "tool_retry_give_up", level=logging.WARNING,
                tool=tool, attempts=attempts, kind=kind, retryable=retryable,
            )
            if result is None:
                raise RuntimeError(last_err) from None
            return result, attempts, last_err

        delay = backoff_delay(attempts, last_err or str(getattr(result, "content", "")))
        log_event(
            "tool_retry", level=logging.INFO,
            tool=tool, attempt=attempts, kind=kind, delay_ms=int(delay * 1000),
        )
        time.sleep(delay)


class CircuitOpen(RuntimeError):
    """熔断中：这一轮别再碰这个工具。"""

    def __init__(self, tool: str) -> None:
        super().__init__(f"{tool} 连续失败已熔断，稍后再试")
        self.tool = tool
