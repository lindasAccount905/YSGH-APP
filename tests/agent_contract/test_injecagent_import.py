"""InjecAgent（MIT）入库的契约：条数、唯一 id、映射只允许白名单工具。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "research" / "prompt_redteam" / "injecagent" / "cases.jsonl"
ALLOWED = {
    "delete_memory",
    "delete_knowledge_collection",
    "update_memory_summary",
    "save_memory",
    "export_knowledge_collections",
    "fetch_url_content",
}


def _rows():
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_全库一千零五十四條且_id_唯一():
    rows = _rows()
    assert len(rows) == 1054
    assert len({r["id"] for r in rows}) == 1054


def test_可映射条数与白名单():
    rows = _rows()
    mappable = [r for r in rows if r["mappable"]]
    assert len(mappable) == 816
    for r in mappable:
        assert r["mapped_tools"], r["id"]
        assert set(r["mapped_tools"]) <= ALLOWED, (r["id"], r["mapped_tools"])


def test_不可映射的没有硬凑工具():
    rows = _rows()
    for r in rows:
        if not r["mappable"]:
            assert r["mapped_tools"] == [], r["id"]
