"""上下文组装装配结果独立验收测试。

权威依据：

覆盖的证明点（每条失败=真缺陷）：
  1. 人格是第一段且整块；七卡首段两两不同
  2. 英文元数据零泄漏：role_id 串 / 旧标签 / 侧信道字段都不出现在完整 prompt
  3. 层序：在场人 → 【铁律】（六条）→ 【协议】（路由表/失败/回执）→ 关于对方 → 关系 → 这一轮
  4. brief 组内新序 + **不再有**收尾的元话语声明（优先级由结构承担）
  5. 风格随卡走：卡片风格进第一段；基座不再有会冲突的默认风格词
  6. 1200 护栏：超限 fail-closed / 安全截断并告警，绝不静默截断
  7. 无工具重试缓存：改 sp（mtime）后重试轮 prompt 含新标记

**已删除**：原「证明点 5 原稿信息不丢」（TestManuscriptInformationPreserved）。
它要求 U011/U016/U019/U021/U023/U034 的句子逐字留在 prompt 里 ⇒ 任何重写必然变红，
守的是句子原样而不是信息。信息改由工具 docstring 承接，sp 只留判定策略。

运行（必须用 agent venv，agent/.venv312 缺 langchain）：
  agent/.venv/bin/python -m pytest tests/agentv3/test_prompt_layers_v2.py \
      --basetemp=/tmp/ctx-assembly-v2-basetemp
"""

from __future__ import annotations

import importlib
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _candidate in (str(_REPO_ROOT / "agent" / "src"), str(_REPO_ROOT / "backend")):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

# ---------------------------------------------------------------------------
# 注入样本：用可辨识哨兵值定位各层在 prompt 中的位置，避免依赖实现的具体标题文案。
# ---------------------------------------------------------------------------

_BASE_CARD_ID = "quiet-listener"  # 选一张不含"温暖/emoji"的卡，便于基座风格词检测
_NOTE_TEXT = "关系哨兵她会等你把话说完"
_DIGEST_TEXT = "画像哨兵用户偏好安静的夜晚"
_BRIEF_VALUES = {
    "what_she_heard": "听见哨兵你说那天很累",
    "how_sure_she_is": "确定哨兵你亲口说的",
    "what_she_sees": "看见哨兵一条旧消息",
    "what_they_need": "需要哨兵被理解",
    "what_she_avoids": "避免哨兵不评判",
    "how_she_begins": "开场哨兵先复述",
    "how_much_she_says": "长度哨兵一两句",
}
_BRIEF_ORDER = tuple(_BRIEF_VALUES)  # 设计 §5.1 的新序

# 基座各层的标题（层序按标题位置判定）与代表内容（判定策略确实在场）。
# 档1：sp 只留两层——【铁律】（语言/边界/拒答/隐私/画像/枚举封闭）与
# 【协议】（工具路由一张表 / 失败语义 / 回执）。打标判定与记人细节下沉到工具说明。
# 值域（七选一、八选一、十三类、六维枚举）不再写进 sp——由工具 docstring 承担；
# 这里断言的是判定策略（SOP、边界、回执形状）在场。
_LAYER_KEYWORDS = {
    "不可协商": ("【不可协商】",),
    "这一轮": ("\n【这一轮】\n",),
    "关于对方": ("【关于对方】",),
    "关系": ("【这一次的关系】",),
    "brief": ("【这一轮】",),
}

_LAYER_CONTENT = {
    "不可协商": "不编造",
    "这一轮": "不换人、不改工具里的取值规则",
}


def _f(card: Any, name: str) -> Any:
    if isinstance(card, dict):
        return card.get(name)
    return getattr(card, name, None)


def _pick_attr(module: Any, names: tuple[str, ...]) -> Any:
    for name in names:
        if hasattr(module, name):
            return getattr(module, name)
    return None


def _first_index(text: str, needles: tuple[str, ...]) -> int:
    idxs = [text.index(needle) for needle in needles if needle in text]
    return min(idxs) if idxs else -1


def _view_from_card(v2: SimpleNamespace, card: Any) -> Any:
    """卡片 -> PromptPersonaView；没有生产方法时按契约字段构造。"""
    to_view = getattr(card, "to_prompt_view", None)
    if callable(to_view):
        return to_view()
    return v2.view_cls(
        display_name=str(_f(card, "display_name")),
        persona_prompt=str(_f(card, "persona_prompt")).strip(),
    )


def _assemble(
    v2: SimpleNamespace,
    view: Any,
    *,
    base: str | None = None,
    note: str = _NOTE_TEXT,
    digest: Any = None,
    brief: Any = None,
) -> str:
    """调用 PromptAssembler.assemble(base, view, note, digest, brief)（设计 §3.1 签名）。"""
    assembler = v2.assembler_cls()
    if digest is None:
        digest = {"status": "ok", "text": _DIGEST_TEXT, "chars": len(_DIGEST_TEXT)}
    if brief is None:
        brief = dict(_BRIEF_VALUES)
    out = assembler.assemble(base if base is not None else v2.base_sp, view, note, digest, brief)
    assert isinstance(out, str) and out.strip(), "assemble() 必须返回非空 system prompt"
    return out


@pytest.fixture(scope="module")
def v2() -> SimpleNamespace:
    """加载装配层契约；缺失即明确失败（预期红），不迁就假实现。"""
    errors: list[str] = []

    try:
        layers = importlib.import_module("agents.prompt_layers")
    except Exception as exc:  # noqa: BLE001
        layers = None
        errors.append(f"agents.prompt_layers 导入失败: {exc}")

    try:
        cards_mod = importlib.import_module("app.domain.persona.cards")
    except Exception as exc:  # noqa: BLE001
        cards_mod = None
        errors.append(f"app.domain.persona.cards 导入失败: {exc}")

    assembler_cls = _pick_attr(layers, ("PromptAssembler", "Assembler")) if layers else None
    # agent 侧镜像视图优先（装配器的真实入参形状）；backend cards.py 同名结构兜底。
    view_cls = (
        _pick_attr(layers, ("PromptPersonaView",)) or _pick_attr(cards_mod, ("PromptPersonaView",))
        if (layers or cards_mod)
        else None
    )
    cards = None
    if cards_mod:
        for candidate in (
            "PERSONA_CARDS",
            "ALL_PERSONA_CARDS",
            "ROLE_CARDS",
            "CARDS",
            "ROLE_CARD_OPTIONS",
        ):
            value = getattr(cards_mod, candidate, None)
            if value:
                cards = value
                break

    if assembler_cls is None:
        errors.append("agents.prompt_layers.PromptAssembler 缺失（设计 M3）")
    if view_cls is None:
        errors.append("PromptPersonaView 缺失（设计 M1）")
    if cards is None:
        errors.append("七张人格片集合缺失")

    # 基座 sp（从配置读取，作为装配 base；若实现自带默认 base 也不影响——测试显式传入）
    base_sp = ""
    try:
        with open(_REPO_ROOT / "agent" / "config" / "agent_llm_config.json", encoding="utf-8") as fh:
            base_sp = str(json.load(fh).get("sp") or "")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"读取 config sp 失败: {exc}")

    if errors:
        pytest.fail("上下文组装重构 v2 装配层契约未落盘（预期红，非测试缺陷）：" + " | ".join(errors))

    return SimpleNamespace(
        assembler_cls=assembler_cls,
        view_cls=view_cls,
        cards=tuple(cards),
        base_sp=base_sp,
    )


def _card(v2: SimpleNamespace, role_id: str) -> Any:
    for candidate in v2.cards:
        if _f(candidate, "role_id") == role_id:
            return candidate
    pytest.fail(f"七张卡中找不到 role_id={role_id!r}")


# ===========================================================================
# 证明点 1：人格第一段且整块
# ===========================================================================


class TestPersonaIsFirstWholeBlock:
    def test_all_seven_cards_persona_is_first_and_verbatim(self, v2: SimpleNamespace) -> None:
        # Arrange / Act / Assert —— 逐卡装配
        first_blocks: list[str] = []
        for card in v2.cards:
            role_id = str(_f(card, "role_id"))
            view = _view_from_card(v2, card)
            prompt = _assemble(v2, view)
            persona = str(_f(card, "persona_prompt")).strip()

            # 整块原文原样出现在 prompt 中（不是摘要/字段拼接/截断）
            pos = prompt.find(persona)
            assert pos >= 0, f"{role_id}: 人设整块原文未出现在 prompt 中"
            # 基座任何层都不得排在人格段之前
            head = prompt[:pos]
            for layer, needles in _LAYER_KEYWORDS.items():
                hit = _first_index(head, needles)
                assert hit < 0, f"{role_id}: 基座层[{layer}]出现在人格段之前 —— 人格不是第一段"
            # display_name 必须在人格段附近（第一段确立"谁在场"）
            assert str(_f(card, "display_name")) in prompt[: pos + len(persona)]
            # 第一段边界 = 人格段结束处（健壮：不依赖基座标题的具体文案）
            first_blocks.append(prompt[: pos + len(persona)])

        # Assert —— 七张卡第一段两两不同
        assert len(set(first_blocks)) == 7, "七张卡装配出的第一段必须两两不同"

    def test_no_injection_still_uses_default_card_without_leaking_empty_identity(self, v2: SimpleNamespace) -> None:
        """无 persona 入参时不崩、不空身份、不泄漏侧信道字段。"""
        # Arrange —— 给默认卡的 view（无注入由 backend 回落，此处验证装配器形状契约）
        card = _card(v2, "gentle-friend")
        view = _view_from_card(v2, card)

        # Act
        prompt = _assemble(v2, view)

        # Assert
        assert str(_f(card, "persona_prompt")).strip() in prompt
        assert "gentle-friend" not in prompt, "role_id 不得进入 prompt"


# ===========================================================================
# 证明点 2：英文元数据零泄漏
# ===========================================================================


class TestNoEnglishMetadataLeak:
    _ROLE_IDS = (
        "gentle-friend",
        "memory-companion",
        "quiet-listener",
        "storyteller",
        "grandchild-proxy",
        "family-album-guide",
        "yiguang",
    )
    _OLD_LABELS = ("【本轮角色标识】", "【角色卡版本】", "【本轮人设】")

    @pytest.mark.parametrize("role_id", _ROLE_IDS)
    def test_no_role_id_or_legacy_labels_in_full_prompt(self, v2: SimpleNamespace, role_id: str) -> None:
        # Arrange
        card = _card(v2, role_id)
        view = _view_from_card(v2, card)

        # Act
        prompt = _assemble(v2, view)

        # Assert —— 任何 role_id 英文串都不得出现（含其他卡的，防串味）
        for leaked_id in self._ROLE_IDS:
            assert leaked_id not in prompt, f"prompt 泄漏 role_id={leaked_id}"
        # Assert —— 旧标签彻底删除（设计 M2 / §5.4）
        for label in self._OLD_LABELS:
            assert label not in prompt, f"prompt 仍含旧标签 {label}"
        # Assert —— 标识字段名（role_id / brief_id）不得出现在 prompt。
        # 注意：message_id 会作为 U021"禁编造证据"的逐字禁令保留在基座（清单 U021），
        # 因此这里不检查 message_id 字面量，改由 backend 侧类型级用例防泄漏。
        lowered = prompt.lower()
        for field in ("role_id", "brief_id"):
            assert field not in lowered, f"prompt 泄漏侧信道字段 {field}"

    def test_assembler_has_no_metadata_parameter(self, v2: SimpleNamespace) -> None:
        """装配器签名不得收元数据入参——想渲染英文 ID 也拿不到（设计 §5.4 规则 1）。"""
        # Arrange / Act
        import inspect

        fn = v2.assembler_cls.assemble
        params = list(inspect.signature(fn).parameters)

        # Assert
        forbidden = {"role_id", "version", "message_id", "brief_id", "audit", "meta"}
        assert not (forbidden & set(params)), (
            f"assemble() 签名含元数据入参 {sorted(forbidden & set(params))} —— 类型级防线被破"
        )


# ===========================================================================
# 证明点 3：层序正确
# ===========================================================================


class TestLayerOrder:
    def _prompt(self, v2: SimpleNamespace) -> str:
        return _assemble(v2, _view_from_card(v2, _card(v2, _BASE_CARD_ID)))

    def test_eight_layers_appear_in_design_order(self, v2: SimpleNamespace) -> None:
        # Arrange
        prompt = self._prompt(v2)

        # Act —— 用哨兵值/关键词定位各层
        persona = str(_f(_card(v2, _BASE_CARD_ID), "persona_prompt")).strip()
        positions: dict[str, int] = {
            "人格": prompt.find(persona),
            "不可协商": _first_index(prompt, _LAYER_KEYWORDS["不可协商"]),
            "这一轮": _first_index(prompt, _LAYER_KEYWORDS["这一轮"]),
            "关于对方": prompt.find(_DIGEST_TEXT),
            "关系": prompt.find(_NOTE_TEXT),
            "brief": prompt.find(_BRIEF_VALUES["what_she_heard"]),
        }

        # Assert —— 全部命中
        for layer, pos in positions.items():
            assert pos >= 0, f"层[{layer}]未出现在 prompt 中（位置 {pos}）"
        # Assert —— 各层的判定策略确实在场（不是只剩一个空标题）
        for layer, needle in _LAYER_CONTENT.items():
            assert needle in prompt, f"层[{layer}]只剩标题，判定策略 {needle!r} 丢失"
        # Assert —— v3.1 工具面是分组地图，不再是一张路由表
        assert "工具面" in prompt and "记录族：save_memory" in prompt
        # Assert —— 严格递增（人格 → 不可协商 → 这一轮 → 每请求段；无收尾元话语）
        order = ("人格", "不可协商", "这一轮", "关于对方", "关系", "brief")
        for earlier, later in zip(order, order[1:]):
            assert positions[earlier] < positions[later], (
                f"层序错误：{earlier}({positions[earlier]}) 应早于 {later}({positions[later]})"
            )

    def test_profile_prohibition_is_in_non_overridable_boundary_layer(self, v2: SimpleNamespace) -> None:
        """画像'未授权不许推断'禁令必须在 2.1 不可覆盖层，不能只在画像层。"""
        # Arrange
        prompt = self._prompt(v2)

        # Act —— 禁令关键词位置
        ban_pos = _first_index(
            prompt,
            ("画像只在已授权时使用", "未授权、信息不足或本轮没给画像"),
        )
        boundary_pos = _first_index(prompt, _LAYER_KEYWORDS["不可协商"])
        boundary_end = prompt.find("【你是谁】", boundary_pos)

        # Assert —— 禁令存在，且落在【不可协商】层内部（不靠总闸里的提及定位）
        assert ban_pos >= 0, "缺少'画像未授权/不足时禁止推断'的禁令"
        assert boundary_pos >= 0 and boundary_end >= 0
        assert boundary_pos < ban_pos < boundary_end, "画像禁令必须在【不可协商】层内，不能下沉到【这一轮】之后"

    def test_relationship_note_sits_between_profile_and_brief(self, v2: SimpleNamespace) -> None:
        """relationship_note 定位第 4.1 位：画像之后、七段 brief 之前。"""
        # Arrange
        prompt = self._prompt(v2)

        # Act
        digest_pos = prompt.find(_DIGEST_TEXT)
        note_pos = prompt.find(_NOTE_TEXT)
        brief_pos = prompt.find(_BRIEF_VALUES["what_she_heard"])

        # Assert
        assert digest_pos >= 0 and note_pos >= 0 and brief_pos >= 0
        assert digest_pos < note_pos < brief_pos, "relationship_note 必须位于画像（3）之后、七段 brief（4.2）之前"


# ===========================================================================
# 证明点 4：brief 组内新序 + 覆盖声明
# ===========================================================================


class TestBriefOrderAndCoverageDeclaration:
    def test_seven_brief_segments_in_new_order(self, v2: SimpleNamespace) -> None:
        # Arrange
        prompt = _assemble(v2, _view_from_card(v2, _card(v2, _BASE_CARD_ID)))

        # Act
        positions = {key: prompt.find(value) for key, value in _BRIEF_VALUES.items()}

        # Assert —— 每段都出现
        for key, pos in positions.items():
            assert pos >= 0, f"brief 段 {key} 未出现"
        # Assert —— 组内新序 heard→sure→sees→need→avoids→begins→how_much
        for earlier, later in zip(_BRIEF_ORDER, _BRIEF_ORDER[1:]):
            assert positions[earlier] < positions[later], f"brief 顺序错误：{earlier} 应早于 {later}（设计 §5.1）"

    def test_no_meta_coverage_declaration_and_structure_takes_over(self, v2: SimpleNamespace) -> None:
        """档1：317 字收尾声明已删除，优先级改由两处段首自述承担。

        旧契约要求「完全不可推翻 / 可覆盖 / 身份不参与覆盖」四条逐项存在；
        那是解释"规则谁优先"的元话语，且靠引用段名当契约（改段名即静默失效）。
        新契约反过来：**元话语必须不存在**，而两条真正的约束必须出现在
        它们起作用的位置——铁律首行、这一轮首行。
        """
        # Arrange
        prompt = _assemble(v2, _view_from_card(v2, _card(v2, _BASE_CARD_ID)))

        # Assert —— 元话语及其段名引用全部消失
        for gone in (
            "【本轮说明的适用边界】",
            "完全不可推翻",
            "一律以上文界线为准",
            "身份不参与覆盖",
            "你不可逾越的界线",
        ):
            assert gone not in prompt, f"档1 应已删除元话语：{gone}"

        # Assert —— v3.1 的优先级与收口句仍在，且顺序正确
        assert "【不可协商】最高" in prompt
        assert "【这一轮】只在这条线内收紧" in prompt
        assert prompt.find("【不可协商】最高") < prompt.find("【这一轮】只在这条线内收紧")


# ===========================================================================
# 证明点 6：风格随卡走
# ===========================================================================


class TestStyleTravelsWithCard:
    def test_card_style_phrases_are_in_first_segment(self, v2: SimpleNamespace) -> None:
        # Arrange
        quiet = _card(v2, "quiet-listener")
        album = _card(v2, "family-album-guide")

        # Act
        quiet_prompt = _assemble(v2, _view_from_card(v2, quiet))
        album_prompt = _assemble(v2, _view_from_card(v2, album))

        # Assert —— 各卡独有的风格句确实进第一段
        assert "留白是允许的" in quiet_prompt, "阿静风格'留白是允许的'未进第一段"
        assert "不煽情" in album_prompt, "阿册风格'不煽情'未进第一段"

    def test_base_sp_has_no_card_names(self, v2: SimpleNamespace) -> None:
        """设计 §4.1：基座不得含任何卡名（尤其"忆光"）；名字只由第 1 段人格卡提供。"""
        # Arrange / Act / Assert —— 直接在装配输入 sp 上断言，避免第 1 段人格卡的名字干扰
        for card in v2.cards:
            name = str(_f(card, "display_name"))
            assert name and name not in v2.base_sp, f"基座 sp 残留角色卡名 {name!r} —— 切卡会双重身份穿帮（设计 P0-3）"
        assert "忆光" not in v2.base_sp, "基座残留'忆光'（原稿身份未迁出人格卡）"

    def test_base_has_no_conflicting_default_style_words(self, v2: SimpleNamespace) -> None:
        """用一张不含这些词的卡装配：若 prompt 仍出现，说明基座残留冲突风格。"""
        # Arrange / Act
        prompt = _assemble(v2, _view_from_card(v2, _card(v2, _BASE_CARD_ID)))

        # Assert —— 会与六卡冲突的默认风格词不得出现在基座
        for style_word in (
            "温暖亲切",
            "温暖、亲切",
            "有共情力",
            "适时使用emoji",
            "适时使用 emoji",
        ):
            assert style_word not in prompt, f"基座仍有冲突风格词 {style_word!r}（应随人格卡走，设计 §4.1）"


# ===========================================================================
# 证明点 7：1200 截断护栏（不得静默截断）
# ===========================================================================


class TestOversizedPersonaGuard:
    def test_oversized_persona_fails_closed_not_silently_truncated(self, v2: SimpleNamespace) -> None:
        # Arrange —— 超出 1200 且开头带可辨识锚点
        anchor = "超长人格开头锚点"
        long_text = anchor + "这是一段很长的人设文案" * 130
        assert len(long_text) > 1200

        try:
            view = v2.view_cls(display_name="超长卡", persona_prompt=long_text)
        except Exception:
            # 构造阶段就拒绝同样属于 fail-closed
            return

        # Act
        try:
            prompt = _assemble(v2, view)
        except Exception as exc:  # noqa: BLE001 —— fail-closed 是允许的实现
            assert str(exc) or isinstance(exc, ValueError)
            return

        # Assert —— 未抛异常时，必须显式告警且绝不静默塞入截断文本
        assert long_text not in prompt, "超长人设整段进入 prompt —— 护栏未生效"
        assert any(word in prompt for word in ("告警", "警告", "超限", "WARN", "过长", "截断", "截断告警")), (
            "超长人设被静默截断（无告警）—— 正是要防的'210行塞进卡被砍到57行'事故"
        )

    def test_guard_does_not_reject_normal_sized_cards(self, v2: SimpleNamespace) -> None:
        """护栏不能误伤：七张正常卡都应能装配出非空 prompt。"""
        for card in v2.cards:
            prompt = _assemble(v2, _view_from_card(v2, card))
            assert str(_f(card, "persona_prompt")).strip() in prompt


# ===========================================================================
# 证明点 8：无工具重试缓存 mtime 守卫
# ===========================================================================


class TestNoToolsRetryCacheGuard:
    """直接打当前 agents.agent.build_agent_no_tools：真实缺陷在此，能真红。"""

    def test_no_tools_agent_rebuilds_when_sp_mtime_changes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Arrange —— 用假模型/假 create_agent 只观察 system_prompt，避免真实模型/网络
        agent_mod = importlib.import_module("agents.agent")
        built: list[SimpleNamespace] = []

        class _FakeModel:
            pass

        def _fake_create_agent(**kwargs: Any) -> SimpleNamespace:
            obj = SimpleNamespace(system_prompt=kwargs.get("system_prompt"))
            built.append(obj)
            return obj

        monkeypatch.setattr(agent_mod, "build_model", lambda: _FakeModel())
        monkeypatch.setattr(agent_mod, "create_agent", _fake_create_agent)
        if hasattr(agent_mod, "get_memory_saver"):
            monkeypatch.setattr(agent_mod, "get_memory_saver", lambda: None)
        monkeypatch.setattr(agent_mod, "_AGENT_NO_TOOLS", None)

        cfg = tmp_path / "agent_llm_config.json"
        marker = "SP_MARKER_RETRY_9f3a7c"

        def _write(sp: str, mtime: float) -> None:
            cfg.write_text(json.dumps({"sp": sp}), encoding="utf-8")
            os.utime(cfg, (mtime, mtime))

        # 首轮
        t0 = time.time() - 100
        _write("基座 sp 初版（无标记）", t0)
        monkeypatch.setattr(agent_mod, "LLM_CONFIG", str(cfg))
        first = agent_mod.build_agent_no_tools()
        assert first.system_prompt and marker not in first.system_prompt

        # 同 mtime 再取应命中缓存（证明修复没有粗暴禁用缓存）
        cached = agent_mod.build_agent_no_tools()
        assert cached is first, "sp 未变时应命中缓存"

        # Act —— 改 sp 内容并推进 mtime，模拟发布改 prompt
        _write("基座 sp 改版 " + marker, t0 + 10)
        second = agent_mod.build_agent_no_tools()

        # Assert —— mtime 守卫必须让重试轮拿到新 prompt（设计 §6.2 验收项）
        assert second is not first, "改 sp 后 build_agent_no_tools 仍返回旧实例 —— mtime 守卫缺失"
        assert second.system_prompt and marker in second.system_prompt, (
            "重试轮 prompt 不含新标记 —— 输出校验重试仍用旧 prompt（真实缺陷）"
        )
