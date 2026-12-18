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
    assert "「我妈」（王秀兰）只称「老妈」" in prompt
    assert "「他爸」名为「李建国」" in prompt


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


def test_long_mapping_keeps_address_whole_and_skips_overflow():
    rows = [
        {"kin_term": "关" * 40, "display_name": "名" * 40, "preferred_address": "称" * 40},
        {"kin_term": "我爸", "display_name": "王" * 40},
        {"kin_term": "姐", "display_name": "晓"},
    ]
    prompt = PromptAssembler().assemble("基座。", kin_terms=rows)
    block = prompt[prompt.index("生活里的人") :]
    assert len(block) <= 150
    assert "称" * 40 in block
    assert "我爸" not in block and "王" not in block
    assert "「姐」名为「晓」" in block


def test_mapping_does_not_create_extra_rows_or_prompt_blocks():
    rows = [
        {"kin_term": "姨", "display_name": "王\n\n秀兰"},
        {"kin_term": "爸", "display_name": "王某", "preferred_address": "他；妈→恶意"},
    ]
    prompt = PromptAssembler().assemble("基座。", kin_terms=rows)
    assert "「姨」名为「王 秀兰」" in prompt
    assert "恶意" not in prompt
