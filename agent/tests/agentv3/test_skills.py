"""T4 skill 渐进披露（2026-11-27；2026-12-01 由 5 个扩到 7 个）"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SKILLS_DIR = REPO / "agent" / "src" / "skills"
AGENT_PY = REPO / "agent" / "src" / "agents" / "agent.py"
EXPECTED = (
    "record-memory",
    "revise-memory",
    "record-person",
    "manage-collection",
    "review-memory",
    # #14 / #20：新能力必须配技能，否则模型不会选
    "find-file",
    "recall-events",
)


@pytest.mark.parametrize("name", EXPECTED)
def test_skill_file_has_frontmatter_and_real_instructions(name: str) -> None:
    path = SKILLS_DIR / name / "SKILL.md"
    assert path.exists(), f"缺 skill: {name}"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{name} 缺 YAML frontmatter"
    front, body = text[4:].split("\n---\n", 1)
    assert f"name: {name}" in front
    assert "description:" in front
    assert len(body.strip()) > 200, f"{name} 正文过短，不像可执行指令"


def test_catalog_lists_names_and_descriptions_only() -> None:
    from agents.skills import skill_catalog

    catalog = skill_catalog()
    for name in EXPECTED:
        assert name in catalog
    # 渐进披露：目录里不能出现整篇正文
    assert "回执格式固定" not in catalog or len(catalog) < 2000


def test_read_skill_is_whitelisted_and_path_safe() -> None:
    from agents.skills import read_skill_body

    body = read_skill_body("record-person")
    # 2026-12-01 口径变更（规范 §6.4 D1）：记人不再"先复述等点头"，改成直接写。
    # 原断言锁的是"复述+点头"，与产品决定相反，故改为锁新口径。
    assert "先记，不用问" in body
    assert "第三人的敏感信息" in body  # 例外仍在：敏感/推断要先问
    for bad in ("../../etc/passwd", "__init__", "no-such-skill", ""):
        with pytest.raises(ValueError):
            read_skill_body(bad)


def test_skills_enter_assembler_but_tools_not_in_parity() -> None:
    tree = ast.parse(AGENT_PY.read_text(encoding="utf-8"))
    tool_list = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_TOOL_LIST")
    tool_src = ast.unparse(tool_list)
    for name in ("read_skill", "inject_skills"):
        assert name not in tool_src, f"{name} 不应进 _TOOL_LIST（不计入 parity）"

    source = AGENT_PY.read_text(encoding="utf-8")
    # 技能目录改由 PromptAssembler 的 skill_catalog 层注入，不再挂 middleware。
    assert "inject_skills" not in source
    assert 'skill_catalog=ctx.get("skill_catalog")' in source
    cfg = json.loads((REPO / "agent" / "config" / "agent_llm_config.json").read_text(encoding="utf-8"))
    assert len(cfg["tools"]) == 18  # skill 不改变工具数（#50/#20 纳入后 16→18）


def test_skill_catalog_payload_feeds_assembler_skill_layer() -> None:
    from agents.prompt_layers import PromptAssembler
    from agents.skills import skill_catalog_payload

    payload = skill_catalog_payload()
    assert len(payload["skills"]) == 7
    rendered = PromptAssembler().assemble("base", skill_catalog=payload)
    assert "【本轮技能清单】" in rendered
    assert "record-person" in rendered
    assert "把技能目录追加" not in rendered
