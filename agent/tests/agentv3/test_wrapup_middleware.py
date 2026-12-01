"""收尾轮与预算边界（2026-12-02 对照业界后补）。

两条业界共识：
  ① run-level deadline 必须在**模型调用边界**也判一次，否则"墙钟"只在工具前生效，
     模型连续两次慢调用就超了；
  ② 预算耗尽后应给最后一次模型调用 `tool_choice="none"`（OpenAI/Anthropic 同款），
     让模型只能说话，而不是继续提议工具、被中间件一条条挡掉。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from agents import run_budget as rb
from agents.agent import wrapup_when_budget_spent


class _Req:
    """ModelRequest 的最小替身：只需要 override 与 tool_choice。"""

    def __init__(self, tool_choice=None):
        self.tool_choice = tool_choice

    def override(self, **kwargs):
        return _Req(kwargs.get("tool_choice", self.tool_choice))


@pytest.fixture(autouse=True)
def _clean():
    rb.reset()
    yield
    rb.reset()


def _inner():
    fn = getattr(wrapup_when_budget_spent, "wrap_model_call", None)
    assert callable(fn), "middleware 入口变了，请同步更新本用例"
    return fn


def _call(req):
    seen = {}

    def handler(r):
        seen["tool_choice"] = r.tool_choice
        return "ok"

    out = _inner()(req, handler)
    return out, seen["tool_choice"]


def test_model_call_limit_forces_final_text_only_turn():
    rb._LOCAL.budget = rb.RunBudget(deadline_s=99, max_model_calls=2, enforce=True)
    _, first = _call(_Req())
    assert first is None, "第 1 次模型调用不该被限制"
    _, second = _call(_Req())
    assert second == "none", "到第 2 次应强制 tool_choice=none，只许说话"
    assert rb.current().wrapup is True


def test_deadline_is_enforced_at_model_boundary():
    """墙钟在模型边界也要生效——这是原来漏掉的那一层。"""
    import time

    budget = rb.RunBudget(deadline_s=0.01, max_model_calls=9, enforce=True)
    rb._LOCAL.budget = budget
    time.sleep(0.02)
    _, choice = _call(_Req())
    assert choice == "none"
    assert "秒" in budget.stop_reason


def test_shadow_mode_does_not_change_behavior():
    """A 组只观测：即使超预算也不改 tool_choice（否则等于悄悄降级）。"""
    budget = rb.RunBudget(deadline_s=0.01, max_model_calls=1, enforce=False)
    rb._LOCAL.budget = budget
    _, choice = _call(_Req())
    assert choice is None
    assert budget.model_calls == 1


def test_soft_block_does_not_lock_other_tools():
    """同签名重复只挡那个签名，别的工具照常可用（审计 P0-3 的残留）。"""
    b = rb.RunBudget(deadline_s=99, max_repeat=2, enforce=True)
    assert b.check("search_memories", {"q": "a"}) == ""
    assert b.check("search_memories", {"q": "a"}) == ""
    third = b.check("search_memories", {"q": "a"})
    assert third and "同样的参数" in third
    # 关键：别的工具不能被连坐
    assert b.check("list_persons", {}) == ""
    assert b.stop_reason == "", "软拦截不应写全局 stop_reason"


def test_rollout_file_hot_reload_without_restart(tmp_path, monkeypatch):
    """灰度回滚的正路：改文件就生效（env 需要重启容器，不算 5 分钟回滚）。"""
    import json

    from agents import rollout

    path = tmp_path / "rollout.json"
    path.write_text(json.dumps({"pct": 0}), encoding="utf-8")
    monkeypatch.setenv("AGENT_ROLLOUT_FILE", str(path))
    monkeypatch.setenv("AGENT_ROLLOUT_PCT", "100")   # env 优先级更低
    rollout.reset_cache()
    assert rollout.rollout_pct() == 0
    assert rollout.variant_for("user-1") == "A"

    path.write_text(json.dumps({"pct": 100}), encoding="utf-8")
    # 同一个进程内立刻读到新值（按 mtime 失效，不重启）
    assert rollout.rollout_pct() == 100
    assert rollout.variant_for("user-1") == "B"
    rollout.reset_cache()


def test_remaining_budget_is_bound_as_model_timeout(monkeypatch):
    """deadline 要单调递减到模型层：剩余 9 秒时，这次调用最多等 9 秒。"""
    import time

    import lingqu_chat_model

    monkeypatch.setattr(lingqu_chat_model, "backend_name", lambda: "lingqu")
    budget = rb.RunBudget(deadline_s=10, max_model_calls=9, enforce=True)
    rb._LOCAL.budget = budget
    time.sleep(0.3)

    seen = {}

    class _Req:
        tool_choice = None
        model_settings = {}

        def override(self, **kwargs):
            new = _Req()
            new.tool_choice = kwargs.get("tool_choice", self.tool_choice)
            new.model_settings = kwargs.get("model_settings", self.model_settings)
            return new

    def handler(req):
        seen["settings"] = req.model_settings
        return "ok"

    getattr(wrapup_when_budget_spent, "wrap_model_call")(_Req(), handler)
    assert 5.0 <= seen["settings"]["timeout"] <= 10.0
