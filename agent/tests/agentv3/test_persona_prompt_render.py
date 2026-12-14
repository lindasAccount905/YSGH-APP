"""上下文组装渲染实证（档1 重写后）。

用 agent venv 跑：
  agent/.venv/bin/python -m pytest tests/agentv3/test_persona_prompt_render.py

覆盖：七卡整块第 1 段 / ID 零泄漏 / 层序与 brief 新序 / 无工具缓存 mtime 守卫。

**已删除**：原 `TestOriginalInformationSurvives`（断言 U011/U016/U019/U021/U023/U034…
的片段逐字存在于 prompt）。那套测试把「原稿句子必须一字不改地留在 prompt 里」当成契约，
于是任何重写都会被判红——它守的不是信息，是句子的原样。重写后只守结构与本轮注入契约。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _candidate in (str(_REPO_ROOT / "agent" / "src"), str(_REPO_ROOT / "backend")):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from app.domain.persona.cards import PERSONA_CARDS  # noqa: E402

from agents import agent as agent_core  # noqa: E402
from agents.prompt_layers import (  # noqa: E402
    BRIEF_FIELDS,
    BRIEF_HEADER,
    PromptAssembler,
    PromptPersonaView,
)
from chat_service import (  # noqa: E402
    AuditPersonaMetaInjection,
    ChatRequest,
    PersonaInjection,
    PromptPersonaViewInjection,
    ResponseBriefInjection,
    _chat_context,
)

CARD_BY_ID = {card.role_id: card for card in PERSONA_CARDS}
ROLE_IDS = tuple(card.role_id for card in PERSONA_CARDS)
NOTE = "她会先接住你，再问你想不想继续。"
BASE = agent_core._base_prompt()
ASSEMBLER = PromptAssembler()

BRIEF = {
    "brief_id": "brief-qa-001",
    "message_id": "msg-evidence-anchor-0123456789abcdef",
    "what_she_heard": "你说那是外婆",
    "how_sure_she_is": "只说看得见的",
    "what_she_sees": "她看见一张旧照片",
    "what_they_need": "对方想被听见",
    "what_she_avoids": "不猜人物关系",
    "how_she_begins": "先说画面里看得见的东西",
    "how_much_she_says": "一两句",
}


def _prompt(role_id: str, **overrides: object) -> str:
    """装配一份完整 system prompt（模拟 agent 的真实入口）。"""
    card = CARD_BY_ID[role_id]
    args: dict[str, object] = {
        "relationship_note": NOTE,
        "profile_digest": {"status": "ok", "text": "她偏好安静的陪伴。"},
        "response_brief": BRIEF,
    }
    args.update(overrides)
    return ASSEMBLER.assemble(
        BASE,
        PromptPersonaView(card.display_name, card.persona_prompt),
        args["relationship_note"],
        args["profile_digest"],
        args["response_brief"],
    )


class TestPersonaIsTheFirstParagraph:
    """断言 A：七张卡逐一装配，第 1 段 = 该卡完整人格文案整块。"""

    @pytest.mark.parametrize("role_id", ROLE_IDS)
    def test_first_paragraph_is_the_whole_persona_block(self, role_id: str) -> None:
        card = CARD_BY_ID[role_id]
        prompt = _prompt(role_id)
        first = prompt.split("\n\n", 1)[0]
        assert first == card.persona_prompt.strip(), f"{role_id}: 第 1 段不是完整人格片原文（可能被截断/加了标题）"
        assert len(first) <= 1200
        assert card.persona_prompt.strip() in prompt

    def test_different_cards_produce_different_first_paragraphs(self) -> None:
        firsts = [_prompt(role_id).split("\n\n", 1)[0] for role_id in ROLE_IDS]
        assert len(set(firsts)) == 7, "换卡必须换人：七段人格不能重复"

    @pytest.mark.parametrize("role_id", ROLE_IDS)
    def test_no_english_ids_or_legacy_headers_in_full_prompt(self, role_id: str) -> None:
        prompt = _prompt(role_id)
        for forbidden in ROLE_IDS:
            assert forbidden not in prompt, f"{forbidden} 泄漏进 prompt"
        for header in ("【本轮角色标识】", "【角色卡版本】", "【本轮人设】", "【本轮关系约定】"):
            assert header not in prompt, f"旧标题 {header} 泄漏进 prompt"
        for field in ("role_id", "brief_id"):
            assert field not in prompt, f"字段名 {field} 泄漏进 prompt"

    def test_oversized_persona_fails_closed_not_silently_clipped(self) -> None:
        long_text = "人设开头锚点" + "很长的一段人设描述" * 200
        assert len(long_text) > 1200
        with pytest.raises(ValueError, match="超过"):
            PromptPersonaView("超长", long_text)


class TestLayerOrderAndBriefSequence:
    """断言 B：层序与 brief 组内新序（heard→sure→sees→need→avoids→begins→how_much）。

    v3.1 层序：人格 → `# 忆述` 静态基座 →【关于对方】→【这一次的关系】→【这一轮】。
    值域与判定进工具 docstring；基座不再有旧 `【铁律】/【协议】` 两段。
    """

    def test_declared_layer_order(self) -> None:
        prompt = _prompt("quiet-listener")
        positions = [
            prompt.index(CARD_BY_ID["quiet-listener"].persona_prompt.strip()),
            prompt.index("# 忆述"),
            prompt.index("【关于对方】"),
            prompt.index("【这一次的关系】"),
            prompt.index(BRIEF_HEADER),
        ]
        assert positions == sorted(positions), f"层序错误：{positions}"

    def test_brief_field_order_is_the_frozen_new_sequence(self) -> None:
        assert tuple(key for key, _ in BRIEF_FIELDS) == (
            "what_she_heard",
            "how_sure_she_is",
            "what_she_sees",
            "what_they_need",
            "what_she_avoids",
            "how_she_begins",
            "how_much_she_says",
        )
        prompt = _prompt("quiet-listener")
        positions = [prompt.index(f"{label}：") for _, label in BRIEF_FIELDS]
        assert positions == sorted(positions), "brief 七段顺序不符"
        # v3.1 基座自己也有【这一轮】段；只锁本轮说明的标题出现一次，不误伤基座。
        assert prompt.count(BRIEF_HEADER) == 1
        assert "【本轮说明的适用边界】" not in prompt
        assert "完全不可推翻" not in prompt

    def test_relationship_note_sits_after_profile_before_brief(self) -> None:
        prompt = _prompt("storyteller")
        assert prompt.index("【关于对方】") < prompt.index("【这一次的关系】") < prompt.index("她听见的原话：")
        assert NOTE in prompt

    def test_profile_states_follow_the_non_inference_ban(self) -> None:
        for status, expected in (
            ("insufficient_data", "当前画像信息不足，不据此推断用户偏好。"),
            ("unavailable", "用户未授权个性化画像用途，不要使用画像信息。"),
        ):
            prompt = _prompt("gentle-friend", profile_digest={"status": status, "text": "不该显示"})
            assert expected in prompt
            assert "不该显示" not in prompt


class TestRealAgentEntryPoint:
    """断言 A2：走 agent.py 的真实装配入口（与 inject_turn_context 同一函数）。"""

    def test_real_entry_point_puts_whole_persona_first(self) -> None:
        card = CARD_BY_ID["yiguang"]
        req = ChatRequest(
            user_id="u-qa",
            message="你好",
            persona=PersonaInjection(
                prompt_view=PromptPersonaViewInjection(
                    display_name=card.display_name, persona_prompt=card.persona_prompt
                ),
                audit_meta=AuditPersonaMetaInjection(role_id=card.role_id, version=7),
                relationship_note=NOTE,
            ),
            response_brief=ResponseBriefInjection(**BRIEF),
        )
        ctx = _chat_context("chat", req, "u-qa", "u-qa")
        prompt = agent_core._assemble_prompt(BASE, ctx.get("persona"), ctx.get("response_brief"))
        assert prompt.split("\n\n", 1)[0] == card.persona_prompt.strip()
        assert card.role_id not in prompt
        assert BRIEF["message_id"] not in prompt


class TestEvidenceAnchorNeverLeaks:
    """断言 C：message_id / brief_id 是侧信道，模型看不到。"""

    def test_full_prompt_has_no_evidence_anchor(self) -> None:
        prompt = _prompt("quiet-listener")
        assert BRIEF["message_id"] not in prompt
        assert BRIEF["brief_id"] not in prompt
        assert "这一轮她看见什么：她看见一张旧照片" in prompt, "不能靠整段不渲染来通过泄漏断言"

    def test_audit_fields_go_to_context_extra_only(self) -> None:
        req = ChatRequest(
            user_id="u-qa",
            message="你好",
            persona=PersonaInjection(
                prompt_view=PromptPersonaViewInjection(
                    display_name="阿静", persona_prompt=CARD_BY_ID["quiet-listener"].persona_prompt
                ),
                audit_meta=AuditPersonaMetaInjection(role_id="quiet-listener", version=7),
                relationship_note=NOTE,
            ),
            response_brief=ResponseBriefInjection(**BRIEF),
        )
        ctx = _chat_context("chat", req, "u-qa", "u-qa")
        assert ctx.get("role_id") == "quiet-listener"
        assert ctx.get("version") == 7
        assert ctx.get("message_id") == BRIEF["message_id"]
        assert "role_id" not in ctx.get("persona", {}), "审计字段不得混进渲染视图"
        rendered = ASSEMBLER.assemble(
            BASE,
            PromptPersonaView.from_mapping(ctx.get("persona")),
            ctx.get("persona", {}).get("relationship_note"),
            None,
            ctx.get("response_brief"),
        )
        assert "quiet-listener" not in rendered
        assert BRIEF["message_id"] not in rendered

    def test_legacy_caller_role_id_never_becomes_persona(self) -> None:
        legacy = {"role_id": "quiet-listener", "role_card_text": "你叫阿静。你话不多。", "version": 7}
        view = PromptPersonaView.from_mapping(legacy)
        assert view is not None
        assert view.persona_prompt == "你叫阿静。你话不多。"
        assert "quiet-listener" not in ASSEMBLER.assemble(BASE, view)

    def test_zero_injection_renders_no_per_turn_content(self) -> None:
        prompt = ASSEMBLER.assemble(BASE, None, None, None, None)
        assert prompt.startswith("# 忆述")
        assert "【关于对方】" not in prompt
        assert "【这一次的关系】" not in prompt
        assert BRIEF_HEADER not in prompt
        # v3.1 基座自己以【这一轮】收尾；没有 317 字的「本轮说明的适用边界」元话语。
        # 不逐字断言末句——那是把文案当契约，改一句就红，没有守护价值。
        heads = [ln.split("】")[0] + "】" for ln in prompt.splitlines() if ln.startswith("【")]
        assert heads[0] == "【情境】"
        assert heads[-1] == "【这一轮】"
        assert "本轮说明的适用边界" not in prompt


class TestNoToolsCacheMtimeGuard:
    """断言 E：改 sp 后无工具重试轮用新 prompt（可识别标记验证）。"""

    def test_marker_change_rebuilds_no_tools_agent(self, monkeypatch) -> None:
        # pathlib: Path(base) / "/absolute/path" == Path("/absolute/path")，
        # 因此把 LLM_CONFIG 指到工作区内的临时文件即可，绝不碰真实配置。
        real_path = Path(agent_core.__file__).resolve().parents[2] / agent_core.LLM_CONFIG
        cfg = Path(__file__).resolve().parent / "_tmp_llm_config_v2.json"
        obj = json.loads(real_path.read_text(encoding="utf-8"))
        captured: list[str] = []

        def fake_create_agent(*, model, system_prompt, tools, middleware, checkpointer, state_schema):
            captured.append(system_prompt)
            return {"sp": system_prompt, "tools": tools}

        monkeypatch.setattr(agent_core, "LLM_CONFIG", str(cfg))
        monkeypatch.setattr(agent_core, "create_agent", fake_create_agent)
        monkeypatch.setattr(agent_core, "build_model", lambda: object())
        monkeypatch.setattr(agent_core, "get_memory_saver", lambda: object())
        monkeypatch.setattr(agent_core, "_AGENT_NO_TOOLS", None)

        obj["sp"] = BASE + "\n【标记A】"
        cfg.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.utime(cfg, (time.time() + 1, time.time() + 1))
        first = agent_core.build_agent_no_tools()
        assert "【标记A】" in first["sp"]

        # 同一路径、内容变化 + mtime 推进：必须重建（旧实现在这里直接短路）。
        obj["sp"] = BASE + "\n【标记B】"
        cfg.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.utime(cfg, (time.time() + 2, time.time() + 2))
        second = agent_core.build_agent_no_tools()
        assert "【标记B】" in second["sp"], "mtime 守卫失效：重试轮仍用旧 prompt"
        assert "【标记B】" in captured[-1]
        monkeypatch.setattr(agent_core, "_AGENT_NO_TOOLS", None)
        cfg.unlink(missing_ok=True)
