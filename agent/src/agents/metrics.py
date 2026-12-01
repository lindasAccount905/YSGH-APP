"""进程内指标（任务书 03 · H-09）。

为什么是进程内
--------------
我们没有 Prometheus 之类的采集端。先把**关键七个数**在进程里累计，
开一个 `/metrics` 读出来，够回答三个问题：
  ① 一轮上下文多长、多少轮开始变长；
  ② 预算拦了多少次、拦得对不对（配合灰度 A/B）；
  ③ 工具回执被压掉多少、有没有压坏。

不追求完整观测体系，只求"出问题时能看见"，而不是靠用户投诉。
进程重启即归零——这是刻意的：这些是"运行态"，不是业务数据。
"""
from __future__ import annotations

import threading
from collections import Counter

_LOCK = threading.Lock()

_STATE: dict[str, float] = {}
_DIST: dict[str, Counter] = {
    "prompt_chars": Counter(),      # 按 2k 分桶的上下文长度分布
    "history_msgs": Counter(),      # 历史消息数分桶
    "tool_calls": Counter(),        # 每轮工具调用次数分桶
    "validator_status": Counter(),  # passed / rewritten / failed
    "stop_reason": Counter(),       # 预算停止原因前缀
    "failure_kind": Counter(),      # 工具失败四类
    "variant": Counter(),           # 灰度分组
    "status_by_variant": Counter(), # B:passed / A:would_stop …（灰度对比的硬门禁用）
    "prompt_clip_block": Counter(), # 哪个块被裁（上下文压缩的真实来源）
}


def observe_turn(
    *,
    prompt_chars: int = 0,
    history_msgs: int = 0,
    tool_calls: int = 0,
    status: str = "",
    stop_reason: str = "",
    variant: str = "",
    tokens_in: int = 0,
    tokens_out: int = 0,
    cost_usd: float = 0.0,
    cost_known: bool = True,
    would_stop: str = "",
    search_calls: int = 0,
    model_calls: int = 0,
    wrapup: bool = False,
) -> None:
    with _LOCK:
        _STATE["turns"] = _STATE.get("turns", 0) + 1
        _STATE["prompt_chars_sum"] = _STATE.get("prompt_chars_sum", 0) + prompt_chars
        _STATE["prompt_chars_max"] = max(_STATE.get("prompt_chars_max", 0), prompt_chars)
        _STATE["tool_calls_sum"] = _STATE.get("tool_calls_sum", 0) + tool_calls
        _STATE["tokens_in_sum"] = _STATE.get("tokens_in_sum", 0) + max(tokens_in, 0)
        _STATE["tokens_out_sum"] = _STATE.get("tokens_out_sum", 0) + max(tokens_out, 0)
        _STATE["cost_usd_sum"] = _STATE.get("cost_usd_sum", 0.0) + max(cost_usd, 0.0)
        _STATE["tokens_in_max"] = max(_STATE.get("tokens_in_max", 0), tokens_in)
        # 网关没回成本时**别把 0 当免费**：单独记"有多少轮是未知成本"
        _STATE["cost_unknown_turns"] = _STATE.get("cost_unknown_turns", 0) + (0 if cost_known else 1)
        _DIST["prompt_chars"][str(prompt_chars // 2000 * 2) + "k"] += 1
        _DIST["history_msgs"][str(history_msgs // 20 * 20) + "+"] += 1
        _DIST["tool_calls"][str(tool_calls)] += 1
        if status:
            _DIST["validator_status"][status] += 1
        if stop_reason:
            _STATE["stopped"] = _STATE.get("stopped", 0) + 1
            _DIST["stop_reason"][stop_reason[:12]] += 1
        if variant:
            _DIST["variant"][variant] += 1
            # 灰度对比不能只看"两组各多少轮"：必须是 **分组 × 结果**。
            # 两个维度分开记，不要二选一：B 组既可能 stopped 也可能 passed，
            # A 组既可能 would_stop 也可能 passed——混成一个键会读不出"误拦率"。
            _DIST["status_by_variant"][f"{variant}:status:{status or 'unknown'}"[:48]] += 1
            if stop_reason:
                _DIST["status_by_variant"][f"{variant}:stopped"[:48]] += 1
            if would_stop:
                _DIST["status_by_variant"][f"{variant}:would_stop"[:48]] += 1
        if search_calls >= 2:
            _STATE["second_search_turns"] = _STATE.get("second_search_turns", 0) + 1
        _STATE["search_calls_sum"] = _STATE.get("search_calls_sum", 0) + max(search_calls, 0)
        _STATE["model_calls_sum"] = _STATE.get("model_calls_sum", 0) + max(model_calls, 0)
        _STATE["model_calls_max"] = max(_STATE.get("model_calls_max", 0), model_calls)
        if wrapup:
            _STATE["wrapup_turns"] = _STATE.get("wrapup_turns", 0) + 1


def observe_prompt_clip(block: str, before: int, after: int) -> None:
    """prompt 块被预算裁剪 = 一次"上下文压缩"。记次数、被裁字符与块名。"""
    with _LOCK:
        _STATE["prompt_clips"] = _STATE.get("prompt_clips", 0) + 1
        _STATE["prompt_clip_chars"] = _STATE.get("prompt_clip_chars", 0) + max(before - after, 0)
        _DIST["prompt_clip_block"][block or "?"] += 1


def observe_truncation(dropped: int) -> None:
    """滑动窗口真的丢了消息（不是日志节流后的计数）。"""
    with _LOCK:
        _STATE["truncations"] = _STATE.get("truncations", 0) + 1
        _STATE["truncated_msgs"] = _STATE.get("truncated_msgs", 0) + max(dropped, 0)


def observe_failure(kind: str) -> None:
    with _LOCK:
        _DIST["failure_kind"][kind or "unknown"] += 1


def snapshot() -> dict:
    with _LOCK:
        turns = _STATE.get("turns", 0) or 0
        return {
            "turns": turns,
            "stopped_turns": _STATE.get("stopped", 0),
            "prompt_chars_avg": int(_STATE.get("prompt_chars_sum", 0) / turns) if turns else 0,
            "prompt_chars_max": _STATE.get("prompt_chars_max", 0),
            "tool_calls_avg": round(_STATE.get("tool_calls_sum", 0) / turns, 2) if turns else 0,
            # token / 成本：H-09 的成本项。cost_usd 只在 cost_known 的轮次上有意义，
            # 所以同时暴露"未知成本的轮数"，避免把 0 读成"免费"。
            "tokens_in_avg": int(_STATE.get("tokens_in_sum", 0) / turns) if turns else 0,
            "tokens_out_avg": int(_STATE.get("tokens_out_sum", 0) / turns) if turns else 0,
            "tokens_in_max": _STATE.get("tokens_in_max", 0),
            "cost_usd_total": round(_STATE.get("cost_usd_sum", 0.0), 6),
            "cost_usd_avg": round(_STATE.get("cost_usd_sum", 0.0) / turns, 6) if turns else 0.0,
            "cost_unknown_turns": _STATE.get("cost_unknown_turns", 0),
            # H-09：上下文侧的"压缩/截断"实况（离群往往意味着死循环或结果堆积）
            "prompt_clips": _STATE.get("prompt_clips", 0),
            "prompt_clip_chars": _STATE.get("prompt_clip_chars", 0),
            "truncations": _STATE.get("truncations", 0),
            "truncated_msgs": _STATE.get("truncated_msgs", 0),
            "search_calls_avg": round(_STATE.get("search_calls_sum", 0) / turns, 2) if turns else 0,
            "second_search_turns": _STATE.get("second_search_turns", 0),
            "model_calls_avg": round(_STATE.get("model_calls_sum", 0) / turns, 2) if turns else 0,
            "model_calls_max": _STATE.get("model_calls_max", 0),
            "wrapup_turns": _STATE.get("wrapup_turns", 0),
            "distributions": {k: dict(v) for k, v in _DIST.items()},
        }


def reset() -> None:
    """测试用。"""
    with _LOCK:
        _STATE.clear()
        for c in _DIST.values():
            c.clear()
