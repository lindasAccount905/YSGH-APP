"""P-01：8 块拆分必须字节还原，且每块有自己的预算/归属。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from agents.sp_loader import MANIFEST, SP_DIR, load_sp

ROOT = Path(__file__).resolve().parents[3]


def test_拼装结果与_json_sp_逐字一致():
    sp = json.loads((ROOT / "agent" / "config" / "agent_llm_config.json").read_text(encoding="utf-8"))["sp"]
    assert load_sp() == sp
    assert (
        hashlib.sha1(load_sp().encode(), usedforsecurity=False).hexdigest()
        == hashlib.sha1(sp.encode(), usedforsecurity=False).hexdigest()
    )


def test_八个块且顺序固定():
    blocks = json.loads(MANIFEST.read_text(encoding="utf-8"))["blocks"]
    assert [b["name"] for b in blocks] == [
        "context",
        "nonnegotiable",
        "who",
        "how_speak",
        "memory",
        "how_do",
        "gate",
        "turn",
    ]
    assert [b["order"] for b in blocks] == list(range(8))


def test_每块有独立预算与归属且不超预算():
    blocks = json.loads(MANIFEST.read_text(encoding="utf-8"))["blocks"]
    for b in blocks:
        text = (SP_DIR / b["file"]).read_text(encoding="utf-8").rstrip("\n")
        assert b["owner"] and b["authority"] and b["stability"]
        assert b["budget_chars"] == len(text)
