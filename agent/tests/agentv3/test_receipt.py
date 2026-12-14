"""回执模板已退役（2026-11-30）：工具不再返回 receipt，sp 也不再要求贴模板。

保留文件名是为了让旧 CI 的路径继续收集；断言已反转为「模板不得回来」：
  · save_memory / save_knowledge_collection 的 schema 无 receipt 字段
  · sp 不出现 receipt 字样、旧五段模板或「前 50 字」截断说明
  · 应用负责显示保存确认，模型只给一句自然语言
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT / "agent" / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "agent" / "src"))

from tools import memory_tools as mt  # noqa: E402

CFG = json.loads((_REPO_ROOT / "agent" / "config" / "agent_llm_config.json").read_text(encoding="utf-8"))


def test_memory_tool_schema_has_no_receipt() -> None:
    props = mt.save_memory.args_schema.model_json_schema()["properties"]
    assert "receipt" not in props


def test_collection_tool_schema_has_no_receipt() -> None:
    props = mt.save_knowledge_collection.args_schema.model_json_schema()["properties"]
    assert "receipt" not in props


def test_sp_does_not_require_or_template_receipt() -> None:
    sp = CFG["sp"]
    assert "receipt" not in sp
    for gone in ("已保存｜", "已收藏｜", "前 50 字"):
        assert gone not in sp, f"旧回执模板又回到 sp：{gone}"
