"""共情三轴守卫（B7-02）—— 适用性闸门与禁语回归。

背景（2026-11-29）：该守卫此前**零测试覆盖**，导致一个自相矛盾的实现长期存在：
`_ack_applicable` 的注释明确写「纯指令（记一下）不进入本轴判定」，实现却用
「≥6 个汉字」当代理判据；`name` 轴更是完全没有适用性闸门。后果是任务型回复
（"✅ 已保存"）被判定缺共情 → 后端抛 CHAT_004 → 7 条对话/回响用例长期红。

本文件钉死两件事：
  1. 任务型指令 ⇒ name/ack 两轴不适用，确认型回复放行；
  2. 有情绪的叙述 ⇒ 两轴照旧生效（不能被上一条顺手放过）；
  3. 禁语扫描对两者一律生效（指令型不是免死金牌）。
"""
from __future__ import annotations

import pytest
from app.domain.guard.empathy import check_empathy


def _codes(verdict) -> list[str]:
    return [v.code for v in verdict.violations]


@pytest.mark.parametrize(
    "user_text, reply_text",
    [
        ("帮我记住：今天读完一本书", "✅ 已保存\n📝 内容：测试"),
        ("记一下，明天买牛奶", "好的，已经记下来了。"),
        ("查一下我上周拍的照片", "找到了 3 张。"),
        ("保存这段话", "已保存。"),
    ],
)
def test_pure_instruction_does_not_demand_empathy(user_text: str, reply_text: str) -> None:
    """任务型指令：确认型回复通过，不再因"没点名/没承认感受"被拦。"""
    verdict = check_empathy(user_text, reply_text)
    assert verdict.status == "pass", _codes(verdict)


def test_emotional_narrative_still_requires_acknowledgement() -> None:
    """有情绪的叙述：只回"已保存"仍应判缺失（修复不能顺手放过共情要求）。"""
    verdict = check_empathy("今天去看妈妈，她瘦了好多，我很难过", "✅ 已保存")
    assert verdict.status == "needs_rewrite"
    assert "name:no_addressee" in _codes(verdict)
    assert "acknowledge:no_ack" in _codes(verdict)


def test_emotional_narrative_passes_when_reply_acknowledges() -> None:
    verdict = check_empathy(
        "今天去看妈妈，她瘦了好多，我很难过",
        "听你这么说我也揪心，看到妈妈瘦了，难过是应该的。",
    )
    assert verdict.status == "pass", _codes(verdict)


def test_instruction_with_emotion_word_is_not_exempted() -> None:
    """带情绪词的指令不算纯指令——"帮我记住，我很难过" 仍要求承认感受。"""
    verdict = check_empathy("帮我记住，我很难过", "✅ 已保存")
    assert verdict.status == "needs_rewrite"
    assert "acknowledge:no_ack" in _codes(verdict)


def test_taboo_still_scanned_for_instructions() -> None:
    """禁语对指令型同样生效：别想太多 = 越界，不因"任务型"被放过。"""
    verdict = check_empathy("帮我记住：今天读完一本书", "已保存。别想太多。")
    assert verdict.status == "needs_rewrite"
    assert any(v.axis == "judge" for v in verdict.violations)


def test_crisis_skips_requirement_but_keeps_taboo() -> None:
    """危机固定话术：跳过要求型判定，但禁语仍要扫。"""
    ok = check_empathy("我不太想活了", "我在。现在就陪你，先别一个人待着。", crisis=True)
    assert ok.status == "pass", _codes(ok)
    bad = check_empathy("我不太想活了", "别想太多", crisis=True)
    assert bad.status == "reject"
