"""H-07 对齐业界：退避+抖动、只重试瞬时错、熔断、近似循环、破坏性限次。"""

from __future__ import annotations

import pytest

from agents import resilience as rs, run_budget as rb


@pytest.fixture(autouse=True)
def _clean():
    rs.reset()
    yield
    rs.reset()


# ── 退避 ────────────────────────────────────────────────────────
def test_backoff_is_exponential_bounded_and_jittered():
    d1 = [rs.backoff_delay(1) for _ in range(20)]
    d3 = [rs.backoff_delay(3) for _ in range(20)]
    assert all(0 <= x <= 0.2 for x in d1)  # full jitter：0..base
    assert all(0 <= x <= 1.0 for x in d3)  # 封顶 1.0
    assert len(set(round(x, 4) for x in d1)) > 1  # 有抖动，不是定值


def test_retry_after_is_honored_not_truncated():
    """服务端说等 2 秒就等 2 秒（旧实现按 1 秒封顶，等于没尊重）。"""
    assert rs.backoff_delay(1, "429 Retry-After: 2") == 2.0
    assert rs.backoff_delay(1, "retry-after 0") == 0.0
    assert rs.backoff_delay(1, "Retry-After: 600") == rs.MAX_RETRY_AFTER


def test_long_retry_after_skips_retry_instead_of_sleeping(monkeypatch):
    """要求等 60 秒时不睡（那会烧掉单轮预算），直接放弃并带出等待提示。"""
    slept = {"n": 0}
    monkeypatch.setattr(rs.time, "sleep", lambda s: slept.__setitem__("n", slept["n"] + 1))
    h = _flaky(["Error invoking tool: 429 too many requests, retry-after: 60"])
    result, attempts, _ = rs.call("search_memories", h, object(), retryable=True)
    assert attempts == 1
    assert slept["n"] == 0


# ── 熔断 ────────────────────────────────────────────────────────
def test_circuit_blocks_only_failing_user_and_tool(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(rb, "_current_user", lambda: "alice")
    handler = Mock(side_effect=TimeoutError("unavailable"))
    for _ in range(rs.BREAK_AFTER):
        with pytest.raises(RuntimeError, match="TimeoutError"):
            rs.call("save_memory", handler, None, retryable=True)
    with pytest.raises(rs.CircuitOpen):
        rs.call("save_memory", handler, None, retryable=False)
    assert handler.call_count == rs.BREAK_AFTER
    assert rs.call("find_file", lambda _: "ok", None, retryable=True)[0] == "ok"
    monkeypatch.setattr(rb, "_current_user", lambda: "bob")
    assert rs.call("save_memory", lambda _: "ok", None, retryable=False)[0] == "ok"


def test_recovery_probe_executes_once_and_closes(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(rs, "BREAK_SECONDS", 0)
    handler = _flaky(["Error invoking tool: 503 unavailable"] * rs.BREAK_AFTER)
    for _ in range(rs.BREAK_AFTER):
        _, attempts, error = rs.call("save_memory", handler, None, retryable=False)
        assert attempts == 1 and "503" in error
    assert rs._breaker(rb._current_user(), "save_memory").current_state == "open"
    probe = Mock(return_value="saved")
    assert rs.call("save_memory", probe, None, retryable=False) == ("saved", 1, "")
    probe.assert_called_once_with(None)
    assert rs._breaker(rb._current_user(), "save_memory").current_state == "closed"


def test_retries_count_as_one_logical_failure(monkeypatch):
    monkeypatch.setattr(rs.time, "sleep", lambda _: None)
    handler = _flaky(["Error invoking tool: 503 unavailable"] * (rs.MAX_RETRY + 1))
    _, attempts, _ = rs.call("find_file", handler, None, retryable=True)
    assert attempts == rs.MAX_RETRY + 1
    assert rs._breaker(rb._current_user(), "find_file").fail_counter == 1
    assert rs.call("find_file", handler, None, retryable=True)[2] == ""


def test_expired_budget_never_starts_write():
    from unittest.mock import Mock

    handler = Mock()
    with pytest.raises(RuntimeError, match="deadline"):
        rs.call("save_memory", handler, None, retryable=False, timeout_s=0)
    handler.assert_not_called()


def _flaky(errors):
    """前 len(errors) 次返回错误文本，之后成功。"""
    state = {"i": 0}

    def handler(_req):
        from types import SimpleNamespace

        if state["i"] < len(errors):
            text = errors[state["i"]]
            state["i"] += 1
            return SimpleNamespace(content=text)
        return SimpleNamespace(content='{"status":"ok"}')

    return handler


def test_transient_error_on_read_tool_is_retried(monkeypatch):
    monkeypatch.setattr(rs, "MAX_DELAY", 0.01)
    monkeypatch.setattr(rs.time, "sleep", lambda *_: None)
    h = _flaky(["Error invoking tool: 503 unavailable"])
    result, attempts, err = rs.call("search_memories", h, object(), retryable=True)
    assert attempts == 2 and err == ""
    assert "ok" in result.content


def test_permanent_error_is_not_retried(monkeypatch):
    monkeypatch.setattr(rs.time, "sleep", lambda *_: None)
    h = _flaky(["Error invoking tool: 403 不属于当前用户"])
    result, attempts, err = rs.call("search_memories", h, object(), retryable=True)
    assert attempts == 1


def test_write_tool_is_never_retried(monkeypatch):
    """写操作有副作用：哪怕 503 也不许自动重试（会重复写）。"""
    monkeypatch.setattr(rs.time, "sleep", lambda *_: None)
    h = _flaky(["Error invoking tool: 503 unavailable"])
    result, attempts, _ = rs.call("save_memory", h, object(), retryable=False)
    assert attempts == 1


# ── 近似循环：换参数同结果 ──────────────────────────────────────
def test_same_result_with_different_args_stops():
    """结果重复是**软拦截**：只封这个工具，不写全局 stop_reason（否则连坐别的工具）。"""
    b = rb.RunBudget(deadline_s=99, enforce=True)
    same = '{"items":[]}'
    assert b.record_result("search_memories", same) == ""
    assert b.record_result("search_memories", same) == ""
    assert b.record_result("search_memories", same) != ""
    assert "search_memories" in b.blocked_tools
    assert b.stop_reason == ""
    assert "结果一样" in b.check("search_memories", {"q": "x"})
    assert b.check("list_persons", {}) == ""


# ── 破坏性工具单独限次 ─────────────────────────────────────────
def test_destructive_tool_has_its_own_cap():
    b = rb.RunBudget(deadline_s=99, max_tool_calls=99, reserve_ratio=0, max_per_tool=9, max_destructive=2, enforce=True)
    for i in range(2):
        assert b.check("delete_memory", {"id": i}) == ""
        b.record("delete_memory")
    assert "有后果" in b.check("delete_memory", {"id": 3})


def test_timeout_wrapper_preserves_request_context():
    """线程池不继承 ContextVar：包超时后必须把上下文带进去。

    实测反例：不加 copy_context，save_memory 在工具线程里拿不到 user_id，
    整轮记忆一条都没写（2026-12-02 e2e 15/20 的直接原因）。
    """
    from types import SimpleNamespace

    from yishu.context import request_context

    token = request_context.set(SimpleNamespace(user_id="u-1"))
    try:

        def handler(_req):
            return ("ok", request_context.get().user_id)

        result, timed_out = rs._invoke(handler, None, 2.0)
        assert timed_out is False
        assert result == ("ok", "u-1")
    finally:
        request_context.reset(token)


def test_timed_out_write_does_not_succeed_or_retry(monkeypatch):
    from unittest.mock import Mock

    invoke = Mock(return_value=(None, True))
    monkeypatch.setattr(rs, "_invoke", invoke)
    with pytest.raises(RuntimeError, match="TimeoutError"):
        rs.call("save_memory", lambda _: None, object(), retryable=False, timeout_s=1)
    invoke.assert_called_once()


def test_native_tool_error_honors_remaining_budget(monkeypatch):
    from unittest.mock import Mock

    from langchain_core.messages import ToolMessage

    sleep = Mock()
    monkeypatch.setattr(rs.time, "sleep", sleep)
    failure = ToolMessage(content="503 retry-after: 2", status="error", tool_call_id="read-1")
    handler = Mock(return_value=failure)
    result, attempts, error = rs.call("find_file", handler, None, retryable=True, timeout_s=1)
    assert result is failure and error == failure.content and attempts == 1
    sleep.assert_not_called()
    handler.assert_called_once()


def test_permission_errors_do_not_open_circuit():
    handler = _flaky(["Error invoking tool: 403"] * (rs.BREAK_AFTER + 1))
    for _ in range(rs.BREAK_AFTER + 1):
        _, attempts, error = rs.call("find_file", handler, None, retryable=True)
        assert attempts == 1 and "403" in error
    assert rs.call("find_file", handler, None, retryable=True)[2] == ""
