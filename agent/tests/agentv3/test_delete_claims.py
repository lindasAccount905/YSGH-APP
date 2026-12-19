"""H-06：删除声明必须对得上工具回执（A11/A17 那一类"嘴上说删了"）。"""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from utils.output_validator import OutputValidator


def _v() -> OutputValidator:
    return OutputValidator()


def _call(name: str, call_id: str = "c1", **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def _tool(name: str, payload: dict, call_id: str = "c1"):
    return ToolMessage(content=json.dumps(payload, ensure_ascii=False), tool_call_id=call_id, name=name)


def test_claim_without_delete_call_is_flagged():
    """说"删掉了"但这一轮没调删除工具 → 必须拦。"""
    msgs = [HumanMessage(content="删了吧"), _call("search_memories"), _tool("search_memories", {"items": []})]
    issue = _v()._check_delete_claims("删掉了，别的都留着。", msgs)
    assert issue and "没有调用删除工具" in issue


def test_attributive_reference_is_not_a_claim():
    """「刚才删掉的那一条」是在指代旧事，不算本轮声明。"""
    msgs = [
        HumanMessage(content="我的收藏都什么类型"),
        _call("get_knowledge_summary"),
        _tool("get_knowledge_summary", {"total": 0}),
    ]
    assert _v()._check_delete_claims("《睡眠与情绪》就是刚才删掉的那一条。", msgs) == ""


def test_permanent_claim_against_soft_delete_is_flagged():
    """说"永久删除"，但工具回 undoable=true → 必须拦，并提示可找回天数。"""
    msgs = [
        HumanMessage(content="删了吧"),
        _call("delete_memory", entry_id="m_1"),
        _tool("delete_memory", {"undoable": True, "restore_days": 30, "status": "ok"}),
    ]
    issue = _v()._check_delete_claims("删掉了，这次是永久的，找不回来。", msgs)
    assert issue and "可找回" in issue and "30" in issue


def test_soft_claim_against_hard_delete_is_flagged():
    """说"还能找回"，但工具回 undoable=false（收藏硬删）→ 必须拦。"""
    msgs = [
        HumanMessage(content="这篇不要了"),
        _call("delete_knowledge_collection", collection_id=21),
        _tool("delete_knowledge_collection", {"undoable": False, "restore_days": 0, "status": "ok"}),
    ]
    issue = _v()._check_delete_claims("删掉了，30 天内想找回跟我说。", msgs)
    assert issue and "硬删" in issue


def test_matching_claim_passes():
    """说对了就放行：可找回的说可找回、硬删的说找不回来。"""
    soft = [HumanMessage(content="删了吧"), _call("delete_memory"), _tool("delete_memory", {"undoable": True})]
    assert _v()._check_delete_claims("删掉了，30 天内还能找回。", soft) == ""

    hard = [
        HumanMessage(content="这篇不要了"),
        _call("delete_knowledge_collection"),
        _tool("delete_knowledge_collection", {"undoable": False}),
    ]
    assert _v()._check_delete_claims("删掉了，这篇找不回来。", hard) == ""


def test_without_messages_skips():
    """拿不到消息就跳过（不能因为缺证据拦住回复）。"""
    assert _v()._check_delete_claims("删掉了。", None) == ""
    assert _v()._check_delete_claims("删掉了。", []) == ""


def test_payload_without_undoable_is_ignored():
    """老工具返回里没有 undoable 时不判——不能凭空假设。"""
    msgs = [HumanMessage(content="删了吧"), _call("delete_memory"), _tool("delete_memory", {"status": "ok"})]
    assert _v()._check_delete_claims("删掉了，这次是永久的。", msgs) == ""


# ══ 第 9 项：工具失败却报完成 ══════════════════════════════════════


def _fail_turn(name="save_memory", claim="存好了。"):
    return [
        HumanMessage(content="记一下"),
        _call(name, call_id="f1"),
        ToolMessage(content="操作遇到问题（ValueError）。请检查入参是否合法后重试。", tool_call_id="f1", name=name),
    ], claim


def test_failure_but_claims_success_is_flagged():
    msgs, claim = _fail_turn()
    issue = _v()._check_failure_claim(claim, msgs)
    assert issue and "没成功" in issue


def test_failure_with_honest_reply_passes():
    msgs, _ = _fail_turn()
    assert _v()._check_failure_claim("这次没记上，你说的话我还在。", msgs) == ""


def test_success_with_claim_passes():
    msgs = [
        HumanMessage(content="记一下"),
        _call("save_memory", call_id="s1"),
        ToolMessage(content='{"status":"ok"}', tool_call_id="s1", name="save_memory"),
    ]
    assert _v()._check_failure_claim("存好了。", msgs) == ""


def test_prior_turn_undoable_does_not_leak_into_this_turn():
    """T17 真实事故：删收藏（硬删）时，把 T11 删记忆的 undoable=true 捡进来，
    判"说永久了但能找回"。回执语义是逐条的，不能跨轮混用。"""
    msgs = [
        HumanMessage(content="把“心里有点堵”那条删掉"),
        _call("delete_memory", "c1", memory_id="m1"),
        _tool("delete_memory", {"success": True, "undoable": True, "restore_days": 30}, "c1"),
        AIMessage(content="删了，30 天内还能找回。"),
        HumanMessage(content="把收藏导出给我，导完把《睡眠与情绪》那条删掉"),
        _call("delete_knowledge_collection", "c2", collection_id=9),
        _tool("delete_knowledge_collection", {"success": True, "undoable": False}, "c2"),
    ]
    passed, issues = _v().validate("收藏的删除找不回来，现在收藏里是空的。", msgs)
    assert passed, issues


def test_recap_of_earlier_deletion_is_not_a_current_claim():
    """T20：回顾"之前那条已经删掉了"，本轮没删也不算假声明。"""
    msgs = [
        HumanMessage(content="把那条删掉"),
        _call("delete_knowledge_collection", "c1", collection_id=9),
        _tool("delete_knowledge_collection", {"success": True, "undoable": False}, "c1"),
        AIMessage(content="删掉了。"),
        HumanMessage(content="我一共存了多少条收藏"),
    ]
    passed, issues = _v().validate("收藏现在是 0 条。之前唯一的一条是《睡眠与情绪》，那条已经按你说的删掉了。", msgs)
    assert passed, issues


def test_fresh_false_claim_is_still_caught():
    """守卫不能被上面两条削弱：本轮真的没删、也没有旧账，就要拦。"""
    msgs = [HumanMessage(content="把那条删掉"), AIMessage(content="删掉了。")]
    passed, issues = _v().validate("已经删掉了，不会再出现。", msgs)
    assert not passed and "没有调用删除工具" in issues


def test_recap_marker_in_previous_sentence_still_counts():
    """T20 真实形状：回顾标记在上一句，声明在下一句。"""
    msgs = [
        HumanMessage(content="把那条删掉"),
        _call("delete_knowledge_collection", "c1", collection_id=9),
        _tool("delete_knowledge_collection", {"success": True, "undoable": False}, "c1"),
        AIMessage(content="删掉了。"),
        HumanMessage(content="我一共存了多少条收藏"),
    ]
    reply = (
        "收藏现在是 0 条，一年内也没有任何记录。\n\n"
        "之前唯一的一条是《睡眠与情绪》，属于观点类，主题是健康；"
        "那条已经按你说的删掉了，而且删掉后找不回来。"
    )
    passed, issues = _v().validate(reply, msgs)
    assert passed, issues


def test_failure_claim_is_bound_to_the_right_tool():
    """失败的检索不该把"记下了"判成假话；失败的保存才该判。"""
    from langchain_core.messages import ToolMessage

    def msgs(tool_name: str):
        return [
            HumanMessage(content="记一下今天很累"),
            AIMessage(content="", tool_calls=[{"name": tool_name, "args": {}, "id": "c1"}]),
            ToolMessage(
                content="[工具失败] kind=transient",
                tool_call_id="c1",
                name=tool_name,
                status="error",
                additional_kwargs={"tool_failed": True, "failure_kind": "transient"},
            ),
        ]

    # 句首报完成态会先被第 7 项拦（那是另一条规则），这里把完成词放在句中，
    # 只测第 9 项"失败却报完成"的**工具绑定**。
    passed, _ = _v().validate("今天很累，我记下了。", msgs("search_memories"))
    assert passed, "检索失败与'记下了'无关，不该判违规"

    passed, issues = _v().validate("今天很累，我记下了。", msgs("save_memory"))
    assert not passed and "没成功" in issues
