"""角色卡的"声音"不许被删空（D-008 的护栏）。

背景
----
台账 D-008 原本的判断是「角色卡没有 voice，所以回复必然退回通用助手语域」。
2026-12-01 复核后**这个判断是错的**：真正在用的 `agent/assets/cards/*.json` 六张卡，
每张都有 3 组 `example_dialogue`、4 条 `what_she_never_says` 和一句 `first_message`。

错的判断要撤回，但底下那个风险是真的：**卡的"声音"全是散文，删掉不会有任何测试变红**。
改一次 persona、精简一次 description，`example_dialogue` 就可能被顺手删空，
而回复会慢慢退回通用助手的腔调——没有任何地方会发现。

所以这里锁住三条：有样例、有禁语、有第一句。锁的是"还在"，不是"写得好"——
写得好不好只能人读（见 docs/回复措辞规范_v1.md §8）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

CARDS = Path(__file__).resolve().parents[3] / "agent" / "assets" / "cards"


def _cards() -> list[tuple[str, dict]]:
    if not CARDS.exists():
        pytest.skip(f"角色卡目录不存在：{CARDS}")
    out = []
    for path in sorted(CARDS.glob("*.json")):
        if path.name in {"manifest.json"}:
            continue
        out.append((path.stem, json.loads(path.read_text(encoding="utf-8"))))
    return out


def test_cards_exist():
    assert len(_cards()) >= 6, "运行时角色卡少于 6 张，可能被误删"


@pytest.mark.parametrize("name,card", _cards(), ids=[n for n, _ in _cards()])
def test_card_has_voice(name: str, card: dict) -> None:
    """样例 ≥2、禁语 ≥3、第一句非空 —— 少一样，这个角色就只剩形容词。"""
    ex = card.get("example_dialogue") or []
    never = card.get("what_she_never_says") or []
    assert len(ex) >= 2, f"{name}: 对话样例只有 {len(ex)} 组，至少要 2 组"
    assert len(never) >= 3, f"{name}: 禁语只有 {len(never)} 条，至少要 3 条"
    assert str(card.get("first_message") or "").strip(), f"{name}: 缺 first_message"

    for i, pair in enumerate(ex):
        assert str(pair.get("user") or "").strip(), f"{name}: 第 {i + 1} 组样例缺 user"
        assert str(pair.get("her") or "").strip(), f"{name}: 第 {i + 1} 组样例缺 her"


@pytest.mark.parametrize("name,card", _cards(), ids=[n for n, _ in _cards()])
def test_card_not_just_adjectives(name: str, card: dict) -> None:
    """description 得是"她是谁"，不是形容词清单。

    口径：≥80 字。这条不是审美，是防退化——"温柔、克制、善于倾听"这种 12 个字
    的卡，模型拿到的信息量等于没有，只能退回默认助手语域。
    """
    desc = str(card.get("description") or "")
    assert len(desc) >= 80, f"{name}: description 只有 {len(desc)} 字，太短，写不出这个人"


def test_drafts_are_not_treated_as_cards() -> None:
    """研究草稿目录里不该出现运行时卡的同名字段，避免有人误把它们当卡导入。"""
    drafts = Path(__file__).resolve().parents[3] / "research" / "character-cards" / "_internal-drafts"
    if not drafts.exists():
        pytest.skip("没有草稿目录")
    for path in drafts.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "example_dialogue" not in data, (
            f"{path.name} 已有 example_dialogue：若它要升格为运行时卡，"
            f"应移到 agent/assets/cards/ 并过本文件的校验，而不是留在草稿目录"
        )
