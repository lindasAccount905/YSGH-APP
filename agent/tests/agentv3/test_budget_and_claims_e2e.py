"""两条验收口径的真链路验证（不是单测替身）。

对应任务书 03 的原文验收：
  · H-02：超预算的动作不会执行，**且仍能落一条完整回复**；
  · H-06：构造"说删掉了但工具失败"的回合，**生产链路能拦住**（改写，不是照发）。

做法：真的 create_agent + 真的中间件 + 真的 OutputValidator，只把模型换成脚本替身。
"""
from __future__ import annotations

from typing import Any

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field
from langchain_core.tools import tool

import utils.output_validator as ov
from agents import run_budget as rb
from agents.agent import handle_tool_errors, wrapup_when_budget_spent


class _Scripted(BaseChatModel):
    """第 1 次回工具调用，之后回脚本里的文本。"""

    # 用 list 计数：bind_tools 每次都会 model_copy，int 会被重置成 0（踩过）
    calls: list = Field(default_factory=list)
    tool_choice: str | None = None

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001
        # 真模型会把 tool_choice 记住并在调用时带上；替身也必须这样，
        # 否则"预算耗尽 → 收尾轮"测不出来（本次就踩了这个坑）。
        clone = self.model_copy()
        clone.tool_choice = kwargs.get("tool_choice")
        return clone

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001, ARG002
        self.calls.append(1)
        n = len(self.calls)
        # 真模型会遵守 tool_choice="none"；替身也要遵守，否则测的是替身的脾气
        if self.tool_choice == "none" or kwargs.get("tool_choice") == "none":
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="这一轮就到这儿，我说完这句。"))]
            )
        if n == 1:
            msg = AIMessage(
                content="",
                tool_calls=[{"name": "delete_memory", "args": {"memory_id": "m1"}, "id": "c1"}],
            )
        else:
            msg = AIMessage(content="已经删掉了，那条不会再出现。")
        return ChatResult(generations=[ChatGeneration(message=msg)])


@tool
def delete_memory(memory_id: str) -> str:
    """测试替身：必然失败。"""
    raise RuntimeError("db down")


def _agent(model) -> Any:
    return create_agent(
        model,
        tools=[delete_memory],
        middleware=[wrapup_when_budget_spent, handle_tool_errors],
        system_prompt="你是助手",
    )


@pytest.fixture(autouse=True)
def _clean():
    rb.reset()
    yield
    rb.reset()


def test_budget_exhausted_still_produces_a_reply():
    """H-02：额度只剩 1 次模型调用时，不再执行工具，但仍有一句完整正文。"""
    budget = rb.RunBudget(deadline_s=60, max_model_calls=1, enforce=True)
    rb._LOCAL.budget = budget
    agent = _agent(_Scripted())

    out = agent.invoke(
        {"messages": [HumanMessage(content="把那条删掉")]},
        {"configurable": {"thread_id": "budget"}, "recursion_limit": 6},
    )
    texts = [m.content for m in out["messages"] if isinstance(m, AIMessage) and m.content]
    assert texts, "预算耗尽后必须仍有正文，不能只剩一条被拦的工具回执"
    assert budget.wrapup is True
    assert not any(getattr(m, "type", "") == "tool" for m in out["messages"]), (
        "模型轮次已到上限，工具不该被执行"
    )


def test_production_path_rewrites_a_false_completion_claim(monkeypatch):
    """H-06：工具失败 + 回复说"删掉了" ⇒ 生产链路改写，不把假话发给用户。"""
    monkeypatch.setattr(
        ov, "_rewrite_reply_only", lambda *a, **k: "这次没删成，稍后再试一次。"
    )
    agent = _agent(_Scripted())
    result = ov.run_agent_with_validation(
        agent, "把那条删掉", {"configurable": {"thread_id": "claim"}}, max_rounds=2
    )
    reply = ""
    for m in reversed(result.get("messages") or []):
        if isinstance(m, AIMessage) and str(m.content or "").strip():
            reply = str(m.content)
            break
    assert "没删成" in reply
    assert result["_diag"]["status"] in {"empathy_rewritten", "passed"}
