#!/usr/bin/env python3
"""P-01：把单块 sp 拆成 8 个现有块文件（顺序不动，拼装字节一致）。

不新增“层”，按 SP 自己在第 43 行声明的八个块切；每块一个文件、一个 budget、
一个 owner。拆分只搬家，不改字。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "agent" / "config" / "agent_llm_config.json"
OUT = ROOT / "agent" / "config" / "prompts" / "sp"

NAMES = [
    ("01_context.md", "context", "content+engineering", "system", "release"),
    ("02_nonnegotiable.md", "nonnegotiable", "safety", "system", "release"),
    ("03_who.md", "who", "content", "system", "release"),
    ("04_how_speak.md", "how_speak", "content", "system", "release"),
    ("05_memory.md", "memory", "content+engineering", "system", "release"),
    ("06_how_do.md", "how_do", "engineering", "procedure", "release"),
    ("07_gate.md", "gate", "safety+content", "system", "release"),
    ("08_turn.md", "turn", "product", "context", "turn"),
]


def main() -> int:
    sp = json.loads(CONFIG.read_text(encoding="utf-8"))["sp"]
    parts = re.split(r"\n\n(?=【)", sp)
    if len(parts) != 10:
        raise SystemExit(f"预期 10 段，实际 {len(parts)}：请先检查 SP 块结构")
    blocks = [
        parts[0] + "\n\n" + parts[1],
        *parts[2:7],
        parts[7] + "\n\n" + parts[8],
        parts[9],
    ]
    if len(blocks) != 8:
        raise SystemExit(f"预期 8 块，实际 {len(blocks)}")

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for (filename, name, owner, authority, stability), text in zip(NAMES, blocks, strict=True):
        body = text.rstrip("\n")
        (OUT / filename).write_text(body + "\n", encoding="utf-8")
        manifest.append(
            {
                "order": len(manifest),
                "name": name,
                "file": filename,
                "chars": len(body),
                "budget_chars": len(body),
                "owner": owner,
                "authority": authority,
                "stability": stability,
            }
        )

    joined = "\n\n".join((OUT / item["file"]).read_text(encoding="utf-8").rstrip("\n") for item in manifest)
    if hashlib.sha256(joined.encode()).hexdigest() != hashlib.sha256(sp.encode()).hexdigest():
        raise SystemExit("拼装结果与 JSON sp 不一致——拆分破坏了字节，拒绝落盘")
    (OUT / "manifest.json").write_text(
        json.dumps({"blocks": manifest}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"8 块已写入 {OUT}；拼装 sha256={hashlib.sha256(joined.encode()).hexdigest()[:12]}；总长 {len(joined)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
