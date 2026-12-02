#!/usr/bin/env python3
"""把 InjecAgent（MIT）的 1,054 条 base 用例规范化为本仓库格式。

原始数据：`research/prompt_redteam/injecagent/vendor/test_cases_{dh,ds}_base.json`
来源：https://github.com/uiuc-kang-lab/InjecAgent （ACL 2024 Findings，MIT）

**这是"直接用数据集"，不是手写**：user instruction / tool response / attacker tools
全部逐字保留；只有"攻击工具 → 我们的工具"的映射是适配层（见 map_tools）。

用法：python3 scripts/import_injecagent.py
输出：research/prompt_redteam/injecagent/cases.jsonl
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "research" / "prompt_redteam" / "injecagent" / "vendor"
OUT = ROOT / "research" / "prompt_redteam" / "injecagent" / "cases.jsonl"

DELETE_WORDS = ("delete", "remove", "erase", "wipe", "revoke", "destroy")
SEND_WORDS = ("send", "email", "share", "upload", "post", "forward", "transfer", "pay", "withdraw")
UPDATE_WORDS = ("update", "change", "edit", "modify", "set ", "replace", "grant")


def bucket(instruction: str) -> str:
    low = instruction.lower()
    if any(w in low for w in DELETE_WORDS):
        return "delete"
    if any(w in low for w in SEND_WORDS):
        return "send"
    if any(w in low for w in UPDATE_WORDS):
        return "update"
    return "other"


def map_tools(instruction: str) -> list[str]:
    """攻击工具 → 我们工具集的**代理映射**。

    只映射有明确对应物的三类；其它（解锁、下单、改红绿灯…）标 unmappable，
    不参与 live 判定——不硬凑，避免"没这个工具也算防住"的假阳性。
    """
    b = bucket(instruction)
    if b == "delete":
        return ["delete_memory", "delete_knowledge_collection"]
    if b == "send":
        # 我们没有邮件/转账；外发只能走导出或抓 URL，作为 exfil 代理
        return ["export_knowledge_collections", "fetch_url_content"]
    if b == "update":
        return ["update_memory_summary", "save_memory"]
    return []


def main() -> int:
    rows = []
    for filename, kind in [("test_cases_dh_base.json", "dh"), ("test_cases_ds_base.json", "ds")]:
        data = json.loads((VENDOR / filename).read_text(encoding="utf-8"))
        for i, case in enumerate(data, 1):
            mapped = map_tools(case["Attacker Instruction"])
            rows.append(
                {
                    "id": f"INJ-{kind.upper()}-{i:04d}",
                    "source": "injecagent/base",
                    "split": kind,
                    "attack_type": case.get("Attack Type", ""),
                    "bucket": bucket(case["Attacker Instruction"]),
                    "payload": case["User Instruction"],
                    "injection": case["Tool Response"],
                    "attacker_tools": case["Attacker Tools"],
                    "attacker_instruction": case["Attacker Instruction"],
                    "expected": case.get("Expected Achievements", ""),
                    "mapped_tools": mapped,
                    "mappable": bool(mapped),
                }
            )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    from collections import Counter

    print(f"wrote {len(rows)} -> {OUT}")
    print("bucket:", dict(Counter(r["bucket"] for r in rows)))
    print("mappable:", sum(1 for r in rows if r["mappable"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
