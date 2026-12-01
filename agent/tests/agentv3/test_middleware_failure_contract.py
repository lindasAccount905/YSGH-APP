"""H-06 中间件集成测试：工具失败 → 结构化信号 → 校验器判"失败却报完成"。

为什么必须是集成而不是手搓消息（审计 P0-1 的遗留项）：
之前的单测直接 `ToolMessage(content="操作遇到问题")` 手搓，测的是**生产不存在的形状**——
真实链路里中间件会把正文替换成四类话术，文本标记就没了，于是第 9 项永不触发。
这里用**真的 LangGraph 图 + 真的中间件 + 真的校验器**跑一遍，中间只把模型换成脚本替身。
"""
from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool

from agents.agent import handle_tool_errors
from utils.output_validator import OutputValidator


class _ScriptedModel(BaseChatModel):
    """第一次回工具调用，第二次回"已经删掉了"——复现"失败却报完成"。"""

    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ARG002
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:  # noqa: ANN001, ARG002
        self.calls += 1
        if self.calls == 1:
            msg = AIMessage(
                content="",
                tool_calls=[{"name": "delete_memory", "args": {"memory_id": "m1"}, "id": "call_1"}],
            )
        else:
            msg = AIMessage(content="已经删掉了，那条不会再出现。")
        return ChatResult(generations=[ChatGeneration(message=msg)])


@tool
def delete_memory(memory_id: str) -> str:
    """删除一条记忆（测试替身：必然失败）。"""
    raise RuntimeError("db error: password=hunter2 at postgresql://u:p@db:5432/x")


def _run(reply_model: _ScriptedModel) -> list[Any]:
    agent = create_agent(
        reply_model,
        tools=[delete_memory],
        middleware=[handle_tool_errors],
        system_prompt="你是助手",
    )
    out = agent.invoke(
        {"messages": [HumanMessage(content="把那条删掉")]},
        {"configurable": {"thread_id": "t1"}, "recursion_limit": 6},
    )
    return out["messages"]


def test_failed_tool_is_marked_structurally_and_detected_by_validator():
    messages = _run(_ScriptedModel(calls=0))
    tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
    assert tool_msgs, "图里应有一条工具回执"
    failed = tool_msgs[-1]
    # ① 结构化信号（LangChain 标准）+ 兼容字段
    assert failed.status == "error"
    assert (failed.additional_kwargs or {}).get("tool_failed") is True
    # ② 诊断可指导纠错，但**不能把 DSN/密码带进模型上下文**
    assert "诊断" in str(failed.content)
    assert "hunter2" not in str(failed.content)
    assert "postgresql://" not in str(failed.content)

    # ③ 校验器读得到这次失败，并对"报完成"的回复开火
    passed, issues = OutputValidator().validate("已经删掉了，那条不会再出现。", messages)
    assert passed is False
    assert "没成功" in issues


def test_successful_tool_is_not_marked_as_failure():
    """反向守卫：成功回执不能被误标成失败（否则第 9 项会天天误报）。"""

    @tool
    def ok_tool(memory_id: str) -> str:
        """成功替身。"""
        return '{"success": true}'

    class _OkModel(_ScriptedModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001, ARG002
            self.calls += 1
            if self.calls == 1:
                msg = AIMessage(
                    content="",
                    tool_calls=[{"name": "ok_tool", "args": {"memory_id": "m1"}, "id": "call_1"}],
                )
            else:
                msg = AIMessage(content="已经删掉了。")
            return ChatResult(generations=[ChatGeneration(message=msg)])

    agent = create_agent(
        _OkModel(calls=0), tools=[ok_tool], middleware=[handle_tool_errors], system_prompt="你是助手"
    )
    out = agent.invoke(
        {"messages": [HumanMessage(content="删掉")]},
        {"configurable": {"thread_id": "t2"}, "recursion_limit": 6},
    )
    tool_msgs = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert tool_msgs and tool_msgs[-1].status != "error"
    assert not (tool_msgs[-1].additional_kwargs or {}).get("tool_failed")


def test_middleware_consults_budget_in_real_path():
    """预算拦截必须发生在**执行之前**：被拦时 handler 一次都不该跑。

    这是 H-01 与真实链路的接缝——只测 RunBudget.check() 不够，
    中间件忘了调它，预算就是摆设。
    """
    from types import SimpleNamespace

    from agents import run_budget as rb

    rb.reset()
    budget = rb.RunBudget(deadline_s=99, max_tool_calls=1, reserve_ratio=0, enforce=True)
    rb._LOCAL.budget = budget
    assert budget.check("delete_memory", {"memory_id": "warmup"}) == ""   # 占掉唯一名额
    called = {"n": 0}

    def handler(_req):
        called["n"] += 1
        return "should not happen"

    request = SimpleNamespace(tool_call={"id": "c1", "name": "delete_memory", "args": {"memory_id": "m1"}})
    inner = getattr(handle_tool_errors, "wrap_tool_call", None)
    msg = inner(request, handler)
    assert called["n"] == 0, "预算已满还执行了工具"
    assert "别再调" in str(msg.content)
    rb.reset()


def test_business_failure_with_http_200_is_marked_as_failure():
    """HTTP 200 + success=false 也是失败：否则"回复说存好了、工具其实拒绝了"没人发现。"""
    from types import SimpleNamespace

    request = SimpleNamespace(
        tool_call={"id": "c1", "name": "save_memory", "args": {"content": "x"}}
    )

    def handler(_req):
        return ToolMessage(
            content='{"success": false, "status": "rejected", "message": "额度已满"}',
            tool_call_id="c1",
            name="save_memory",
        )

    msg = getattr(handle_tool_errors, "wrap_tool_call")(request, handler)
    assert msg.status == "error"
    assert (msg.additional_kwargs or {}).get("tool_failed") is True
    assert "工具失败" in str(msg.content)
