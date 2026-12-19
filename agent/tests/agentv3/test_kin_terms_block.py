"""P-10：称谓对照每轮可见，且只占一个 data 块、不超过 150 字。"""

from __future__ import annotations

from agents.prompt_layers import PromptAssembler


def test_称谓对照渲染成数据块():
    prompt = PromptAssembler().assemble(
        "基座。",
        kin_terms=[
            {"kin_term": "我妈", "display_name": "王秀兰", "preferred_address": "老妈"},
            {"kin_term": "他爸", "display_name": "李建国"},
        ],
    )
    assert "生活里的人" in prompt
    assert "「我妈」→老妈（王秀兰）" in prompt
    assert "「他爸」=李建国" in prompt


def test_空称谓不渲染():
    prompt = PromptAssembler().assemble("基座。", kin_terms=[])
    assert "生活里的人" not in prompt


def test_称谓块不超过150字():
    rows = [{"kin_term": f"称呼{i}", "display_name": f"名字{i}"} for i in range(20)]
    prompt = PromptAssembler().assemble("基座。", kin_terms=rows)
    start = prompt.index("生活里的人")
    block = prompt[start:].split("\n\n", 1)[0]
    assert len(block) <= 150


def test_chat_request_把称谓放进本轮上下文():
    from chat_service import ChatRequest, _chat_context

    req = ChatRequest(
        user_id="user-1",
        message="我妈最近怎么样",
        kin_terms=[{"kin_term": "我妈", "display_name": "王秀兰"}],
    )
    ctx = _chat_context("chat", req, "user-1", "user-1")
    assert ctx.extra["kin_terms"][0]["kin_term"] == "我妈"
    assert ctx.extra["kin_terms"][0]["display_name"] == "王秀兰"
    assert ctx.extra["kin_terms"][0]["preferred_address"] == ""
