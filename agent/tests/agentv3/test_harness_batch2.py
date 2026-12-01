"""H-02 收尾预留 / H-08 大结果落库 / H-09 指标 / H-10 灰度。"""
from __future__ import annotations

import json
import time

import pytest

from agents import metrics, rollout
from agents import run_budget as rb


# ── H-02 收尾预留 ────────────────────────────────────────────────
def test_reserve_stops_new_work_before_hard_limit():
    """进入收尾区（后 20%）就不再开新动作，但还没到硬上限。"""
    b = rb.RunBudget(deadline_s=99, max_tool_calls=10, reserve_ratio=0.2, enforce=True)
    for i in range(8):                       # 8 >= 10*0.8
        assert b.check(f"t{i}", i) == ""
        b.record(f"t{i}")
    reason = b.check("t8", 8)
    assert reason and "收尾" in reason


def test_reserve_can_be_disabled():
    b = rb.RunBudget(deadline_s=99, max_tool_calls=10, reserve_ratio=0, enforce=True)
    for i in range(9):
        b.check(f"t{i}", i)
        b.record(f"t{i}")
    assert b.check("t9", 9) == ""


# ── H-10 灰度 ────────────────────────────────────────────────────
def test_bucket_is_deterministic():
    assert rollout.bucket_of("u-1") == rollout.bucket_of("u-1")
    assert 0 <= rollout.bucket_of("") <= 99


def test_variant_follows_pct(monkeypatch):
    monkeypatch.setenv("AGENT_ROLLOUT_PCT", "0")
    assert rollout.variant_for("u-1") == "A"
    monkeypatch.setenv("AGENT_ROLLOUT_PCT", "100")
    assert rollout.variant_for("u-1") == "B"


def test_shadow_mode_records_but_does_not_block():
    """A 组只记录、不拦截：stop_reason 有值，但 check 返回空串。"""
    b = rb.RunBudget(deadline_s=99, max_tool_calls=2, reserve_ratio=0, enforce=False)
    for i in range(3):
        assert b.check(f"t{i}", i) == ""
        b.record(f"t{i}")
    assert b.stop_reason                      # 记下来
    assert b.enforce is False


# ── H-08 判定不需要（原留档模块已删，见审计 B2）──

# ── H-09 指标 ───────────────────────────────────────────────────
def test_metrics_accumulate_and_snapshot():
    metrics.reset()
    metrics.observe_turn(prompt_chars=14500, history_msgs=12, tool_calls=2,
                         status="passed", stop_reason="", variant="B")
    metrics.observe_turn(prompt_chars=15000, history_msgs=40, tool_calls=4,
                         status="passed", stop_reason="时间过去大半了", variant="A")
    metrics.observe_failure("arg")
    metrics.observe_prompt_clip("memory_snapshot", 900, 600)
    snap = metrics.snapshot()
    assert snap["turns"] == 2
    assert snap["stopped_turns"] == 1
    assert snap["prompt_clips"] == 1
    assert snap["prompt_clip_chars"] == 300
    assert snap["prompt_chars_max"] == 15000
    assert snap["distributions"]["variant"] == {"B": 1, "A": 1}
    assert snap["distributions"]["failure_kind"] == {"arg": 1}
    metrics.reset()




def test_shadow_never_blocks_on_any_branch():
    """影子模式下**任何一条**规则都不许拦（时间/收尾/同工具/总次数/同签名）。"""
    b = rb.RunBudget(deadline_s=0.001, max_tool_calls=1, reserve_ratio=0.5,
                     max_repeat=0, max_per_tool=1, enforce=False)
    import time
    time.sleep(0.005)
    blocked = [b.check("same", {"x": 1}) for _ in range(6)]
    assert all(r == "" for r in blocked)
    assert b.stop_reason              # 但仍然记录，供灰度对比
