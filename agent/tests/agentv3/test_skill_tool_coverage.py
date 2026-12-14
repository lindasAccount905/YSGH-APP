"""技能-工具覆盖门禁（#54 · 2026-12-01）

为什么要这条测试：技能（`agent/src/skills/*/SKILL.md`）是模型的**触发说明书**，
但它和工具清单（`agent/src/tools/**` 的 `@tool`）之间没有任何机器校验。历史上
`get_knowledge_summary` 就是这样掉队的——工具在 `_TOOL_LIST` 里、sp 也宣传了，
但 7 个技能一个都没提它，模型没有任何"什么时候该调它"的依据，等于半残。

口径：每个 `@tool` 工具必须满足其一
  1. 被**至少一个** SKILL.md 以完整工具名提到（模型读技能时能看到触发场景）；
  2. 在 `INTENTIONAL_NO_SKILL_TRIGGER` 白名单里，且**白名单必须写明理由**——
     即"这个工具刻意不写技能触发"，理由只能是 sp 已直接约束、或产品上刻意
     不引导模型主动调用。

反向也锁：白名单里出现"其实已被技能覆盖"或"根本不是工具"的名字 → 测试失败
（防白名单变成垃圾桶，把新漏覆盖的工具悄悄塞进去）。

这条测试只读文件、不 import 运行时代码：不依赖 app/DB/网络，纯 unit。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO / "agent" / "src" / "tools"
SKILLS_DIR = REPO / "agent" / "src" / "skills"

# 刻意不写技能触发的工具：{工具名: 理由}
#
# 2026-12-01：`list_persons` 从白名单移除——record-person 技能新增「只问不改」
# 一节后，它已被技能覆盖；白名单只留真正"技能里不该教"的工具。
# 只允许两类理由 —— ① sp（config/agent_llm_config.json 的 sp）已直接约束用法；
# ② 破坏性/导出类操作，产品口径是**不引导模型主动调用**（写技能触发等于教它主动删）。
INTENTIONAL_NO_SKILL_TRIGGER: dict[str, str] = {
    "delete_knowledge_collection": (
        "破坏性操作：产品口径是不引导模型主动删除，只在用户明确说「删掉那篇收藏」时"
        "由 sp 的「收藏族」一句直达；写进技能触发说明等于教模型主动提议删除"
    ),
    "export_knowledge_collections": (
        "sp 的「导出」段已写明链接有效期 15 分钟与空收藏/失败时的说法；"
        "技能（manage-collection）只管入库，导出不重复写触发"
    ),
}


def _tool_names() -> set[str]:
    """扫 `agent/src/tools/*.py`，取出所有 `@tool` 装饰的函数名"""
    names: set[str] = set()
    for path in sorted(TOOLS_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if any(getattr(dec, "id", None) == "tool" for dec in node.decorator_list):
                names.add(node.name)
    return names


def _skill_texts() -> dict[str, str]:
    return {path.parent.name: path.read_text(encoding="utf-8") for path in sorted(SKILLS_DIR.glob("*/SKILL.md"))}


def _mentioned(tool: str, skill_text: str) -> bool:
    """工具名是否被技能提到（整词匹配，避免 `find_file` 命中 `find_files`）"""
    return re.search(rf"\b{re.escape(tool)}\b", skill_text) is not None


def test_tool_list_is_non_empty_and_readable():
    """前置自检：扫不到工具/技能说明扫描口径坏了，不能默默通过"""
    tools = _tool_names()
    assert len(tools) >= 18, f"扫到的 @tool 数量异常: {sorted(tools)}"
    skills = _skill_texts()
    assert len(skills) >= 7, f"扫到的技能数量异常: {sorted(skills)}"


def test_every_tool_is_reachable_from_some_skill():
    """主门禁：每个工具要么被某个技能提到，要么在带理由的白名单里"""
    tools = _tool_names()
    skills = _skill_texts()
    uncovered = []
    for tool in sorted(tools):
        if tool in INTENTIONAL_NO_SKILL_TRIGGER:
            continue
        if not any(_mentioned(tool, text) for text in skills.values()):
            uncovered.append(tool)
    assert not uncovered, (
        "以下工具没有任何 SKILL.md 提到，模型拿不到触发场景"
        f"（补进对应技能，或加进 INTENTIONAL_NO_SKILL_TRIGGER 并写理由）: {uncovered}"
    )


def test_whitelist_entries_are_real_and_actually_uncovered():
    """反向门禁：白名单不能是垃圾桶（留着已覆盖的/不存在的名字）"""
    tools = _tool_names()
    skills = _skill_texts()
    stale = [name for name in INTENTIONAL_NO_SKILL_TRIGGER if name not in tools]
    assert not stale, f"白名单里有不存在的工具名: {stale}"

    redundant = [
        name for name in INTENTIONAL_NO_SKILL_TRIGGER if any(_mentioned(name, text) for text in skills.values())
    ]
    assert not redundant, f"这些工具已被技能覆盖，应从白名单移除: {redundant}"


@pytest.mark.parametrize("tool", sorted(INTENTIONAL_NO_SKILL_TRIGGER))
def test_whitelist_reason_is_substantive(tool: str):
    """理由必须是句子（写得出一句人话），不是 "" / "n/a" 糊过去"""
    reason = INTENTIONAL_NO_SKILL_TRIGGER[tool]
    assert len(reason.strip()) >= 20, f"{tool} 的白名单理由过短，等于没写"
    assert any(key in reason for key in ("sp", "破坏", "产品")), (
        f"{tool} 的理由没落到「sp 已约束」或「产品口径」上: {reason}"
    )


def test_knowledge_summary_has_a_skill_trigger():
    """回归：#54 的原始缺口——收藏概览必须有技能触发说明，不能被踢进白名单"""
    assert "get_knowledge_summary" not in INTENTIONAL_NO_SKILL_TRIGGER
    skills = _skill_texts()
    hit = [name for name, text in skills.items() if _mentioned("get_knowledge_summary", text)]
    assert hit == ["manage-collection"], f"get_knowledge_summary 应由 manage-collection 覆盖，实际: {hit}"
