"""角色卡真实注入（backend 侧）验收测试 —— v2 人格主语版。

设计 v2 §3/§5.4 后的链路：
  1. 七张卡（六张现有 + 忆光）各持独立、可辨识的整块人格文案；
  2. ``_persona_payload`` 输出 **两个视图**：``prompt_view``（只有中文名+人设）
     与 ``audit_meta``（role_id/version，只走侧信道）；
  3. 未知/空 role_id 整卡回落；prompt 视图结构上不含任何英文 ID。

只用 fake port + 纯函数，不连真库；渲染实证在 agent/tests/agentv3。
"""

from __future__ import annotations

import difflib

import pytest
from app.api.chat_helpers import _persona_payload
from app.domain.persona import (
    DEFAULT_ROLE_ID,
    PERSONA_CARDS,
    PERSONA_CARDS_BY_ID,
    YIGUANG_PERSONA_PROMPT,
    YIGUANG_ROLE_ID,
    PersonaSnapshot,
    PromptPersonaView,
    RelationshipChoices,
)


def _snapshot(role_id: str | None, *, user_id: str = "u-qa") -> PersonaSnapshot:
    """构造最小 PersonaSnapshot；role_id 允许脏值，正是回落用例要覆盖的。"""
    return PersonaSnapshot(
        user_id=user_id,
        choices=RelationshipChoices(),
        role_id=role_id,  # type: ignore[arg-type]
        version=3,
        updated_at=None,
        source="user",
    )


class _FakePersonaPort:
    """L2 PersonaPort 替身——_persona_payload 只依赖契约，不碰数据库。"""

    def __init__(self, snapshot: PersonaSnapshot) -> None:
        self._snapshot = snapshot

    def snapshot(self, user_id: str) -> PersonaSnapshot:
        return self._snapshot


class TestSevenCardsCarryWholePersonas:
    """断言 1：七张卡各有独立人格片，而不是六个标签共用一段话。"""

    def test_seven_cards_have_substantive_nonempty_persona_prompts(self) -> None:
        assert len(PERSONA_CARDS) == 7, "六张现有卡 + 忆光 = 七张"
        for card in PERSONA_CARDS:
            prompt = card.persona_prompt.strip()
            assert prompt, f"{card.role_id}: 人格片不能为空"
            assert len(prompt) >= 60, f"{card.role_id}: 疑似 UI 短 intro 冒充人格片"
            assert len(prompt) <= 1200, f"{card.role_id}: 超 1200 字必须 fail-closed"
            assert prompt != card.role_id
            assert card.role_id not in prompt, f"{card.role_id}: 英文 ID 不得当人格"

    def test_persona_prompts_are_pairwise_distinct(self) -> None:
        prompts = [card.persona_prompt.strip() for card in PERSONA_CARDS]
        assert len(set(prompts)) == 7, "七张卡的人格片必须两两不同"
        for i in range(len(prompts)):
            for j in range(i + 1, len(prompts)):
                ratio = difflib.SequenceMatcher(None, prompts[i], prompts[j]).ratio()
                assert ratio < 0.95, (
                    f"{PERSONA_CARDS[i].role_id} 与 {PERSONA_CARDS[j].role_id} 相似度 {ratio:.3f}"
                )

    def test_yiguang_persona_is_verbatim_from_source_lines(self) -> None:
        """忆光片逐字摘自原稿 002 + 145–148，非新创作。"""
        card = PERSONA_CARDS_BY_ID[YIGUANG_ROLE_ID]
        assert card.display_name == "忆光"
        assert card.persona_prompt == YIGUANG_PERSONA_PROMPT
        assert card.persona_prompt.startswith(
            "你是「忆光」，一位温暖、细腻的个人AI记忆助手。"
        )
        assert "你温暖、亲切、有共情力，像朋友一样自然交流。" in card.persona_prompt
        assert "你适时使用emoji增加亲和力（但不过度）。" in card.persona_prompt
        assert "面对悲伤/愤怒等负面情绪时，你先共情再记录。" in card.persona_prompt
        assert "你记录后简洁确认，不打断用户。" in card.persona_prompt
        # 原稿 022 的语气词随风格归卡（team-lead 裁决）：逐字保留，不新创作。
        assert "「这项请求不在我的能力范围内哦～」" in card.persona_prompt


class TestViewHasNoLeakableFields:
    """断言 2：PromptPersonaView 结构上没有 role_id/version/message_id。"""

    def test_prompt_view_schema_is_only_name_and_persona(self) -> None:
        fields = set(PromptPersonaView.__dataclass_fields__)
        assert fields == {"display_name", "persona_prompt"}, fields
        for forbidden in ("role_id", "version", "message_id", "brief_id"):
            assert forbidden not in fields
            assert not hasattr(PromptPersonaView("阿静", "你叫阿静。"), forbidden)

    def test_describe_returns_one_whole_block(self) -> None:
        card = PERSONA_CARDS_BY_ID["quiet-listener"]
        view = card.to_prompt_view()
        assert view.describe() == card.persona_prompt.strip()
        assert view.as_dict() == {
            "display_name": card.display_name,
            "persona_prompt": card.persona_prompt.strip(),
        }

    def test_oversized_persona_fails_closed_instead_of_silent_clip(self) -> None:
        with pytest.raises(ValueError, match="超过"):
            PromptPersonaView("超长", "你叫超长。" * 300)


class TestPayloadSeparatesPromptAndAudit:
    """断言 3：payload 只把 prompt 视图下发，audit 走侧信道。"""

    @pytest.mark.parametrize("card", PERSONA_CARDS, ids=lambda c: c.role_id)
    def test_prompt_view_matches_selected_card(self, card) -> None:
        payload = _persona_payload(_FakePersonaPort(_snapshot(card.role_id)), "u-qa")
        assert payload["prompt_view"] == {
            "display_name": card.display_name,
            "persona_prompt": card.persona_prompt.strip(),
        }
        assert payload["audit_meta"]["role_id"] == card.role_id
        assert payload["audit_meta"]["version"] == 1
        assert "role_id" not in payload["prompt_view"]
        assert "version" not in payload["prompt_view"]
        assert "role_id" not in payload  # 顶层也不再下发标识

    def test_switching_role_id_changes_the_persona_but_not_relationship_note(self) -> None:
        a = _persona_payload(_FakePersonaPort(_snapshot("quiet-listener")), "u-qa")
        b = _persona_payload(_FakePersonaPort(_snapshot("storyteller")), "u-qa")
        assert a["prompt_view"]["persona_prompt"] != b["prompt_view"]["persona_prompt"]
        assert a["relationship_note"] == b["relationship_note"]
        assert a["audit_meta"]["role_id"] != b["audit_meta"]["role_id"]

    @pytest.mark.parametrize("bad_role_id", ["not-a-real-card", "", "   ", None])
    def test_unknown_or_empty_role_id_falls_back_to_whole_card(self, bad_role_id) -> None:
        payload = _persona_payload(_FakePersonaPort(_snapshot(bad_role_id)), "u-qa")
        expected = PERSONA_CARDS_BY_ID[DEFAULT_ROLE_ID]
        assert payload["audit_meta"]["role_id"] == DEFAULT_ROLE_ID
        assert payload["prompt_view"]["persona_prompt"] == expected.persona_prompt.strip()
        if bad_role_id and bad_role_id.strip():
            assert bad_role_id not in str(payload["prompt_view"])
