"""上下文窗口截断必须切在**用户消息边界**（2026-12-02 对照业界后修）。

旧实现 `merged[-MAX_MESSAGES:]` 可能把 assistant 的 tool_calls 与它的 tool 回执
从中间切开 ⇒ 开头是孤儿 ToolMessage、末尾悬空 tool_call，下一次请求 400 或模型误读。
"""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from agents import agent as agent_mod


def _turn(n: int) -> list:
    return [
        HumanMessage(content=f"第 {n} 轮"),
        AIMessage(content="", tool_calls=[{"name": "search_memories", "args": {}, "id": f"c{n}"}]),
        ToolMessage(content="{}", tool_call_id=f"c{n}", name="search_memories"),
        AIMessage(content=f"回复 {n}"),
    ]


def test_cut_lands_on_user_message_and_marks_truncation(monkeypatch):
    monkeypatch.setattr(agent_mod, "MAX_MESSAGES", 10)
    old: list = []
    for i in range(5):
        old = agent_mod._windowed_messages(old, _turn(i))

    assert len(old) <= 11  # 10 条 + 1 条截断提示
    assert isinstance(old[0], SystemMessage)
    assert "更早的对话" in str(old[0].content)
    # 第二条必须是用户消息：不能以孤儿 ToolMessage / AIMessage 开头
    assert isinstance(old[1], HumanMessage)
    # 每条 tool 回执都能找到它对应的 tool_call
    call_ids = {
        call["id"]
        for m in old
        for call in (getattr(m, "tool_calls", None) or [])
    }
    for m in old:
        if isinstance(m, ToolMessage):
            assert m.tool_call_id in call_ids


def test_no_truncation_below_limit(monkeypatch):
    monkeypatch.setattr(agent_mod, "MAX_MESSAGES", 100)
    merged = agent_mod._windowed_messages([], _turn(1))
    assert len(merged) == 4
    assert not isinstance(merged[0], SystemMessage)
