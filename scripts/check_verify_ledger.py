#!/usr/bin/env python3
"""VERIFY 239 项四态台账一致性门禁（功能清单第 27 项 B）。

背景：feature_list.json 把 VERIFY 标 status=completed，但权威台账
（26_C-6_239项测试四态台账）实际是「已过 5 / 未过 1 / 未执行 221 / 不适用 12」。
为防"把未执行偷改成已过"或"报告冒称全绿"，本脚本把台账四态与
机器快照对拍，任何漂移即阻断。

用法：python scripts/check_verify_ledger.py
退出码：0=一致 / 1=漂移 / 2=快照缺失

2026-12-11：`6c97e4d` 按用户决定删除了 `docs/parallel-dev-收尾/`（"记录不作为交付物"），
权威 Markdown 台账随之移除，但机器快照 `docs/evidence/verify-239-four-state-snapshot.json`
保留。因此本门禁改为两级：
- 台账存在 ⇒ 仍做「台账 ↔ 快照」逐项对拍（原来口径）；
- 台账已被删 ⇒ 校验快照**自洽**（总数=四态之和、各态 id 数一致、id 不重叠），
  继续防"把未执行偷改成已过"这类改快照的行为，而不是恒报文件缺失。
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "docs/parallel-dev-收尾/26_C-6_239项测试四态台账_20261023.md"
SNAPSHOT = ROOT / "docs/evidence/verify-239-four-state-snapshot.json"
STATES = ("已过", "未过", "未执行", "不适用")


def parse_ledger(text: str) -> dict[str, str]:
    rows = re.findall(
        r"^\| ([A-Z]+-\d{3}) \|[^|]*\|[^|]*\|[^|]*\|[^|]*\| "
        r"(已过|未过|未执行|不适用) \|",
        text,
        re.M,
    )
    return dict(rows)


def check_snapshot_consistency(snap: dict) -> list[str]:
    """台账已移除时的兜底：快照自身必须自洽，防止"未执行"被偷改成"已过"。"""
    problems: list[str] = []
    counts = snap.get("counts") or {}
    total = snap.get("total")
    if not isinstance(total, int):
        return ["快照缺 total"]
    if sum(counts.get(state, 0) for state in STATES) != total:
        problems.append(f"快照 total 与四态之和不符：total={total} counts={counts}")
    for state, key in (("已过", "passed_ids"), ("未过", "failed_ids"), ("不适用", "not_applicable_ids")):
        ids = snap.get(key) or []
        if len(ids) != counts.get(state, 0):
            problems.append(f"{state} id 数与 counts 不符：{len(ids)} != {counts.get(state, 0)}")
    listed = [i for key in ("passed_ids", "failed_ids", "not_applicable_ids") for i in (snap.get(key) or [])]
    if len(set(listed)) != len(listed):
        problems.append("快照 id 有重复（同一项不能同时落两种状态）")
    return problems


def main() -> int:
    if not SNAPSHOT.exists():
        print(f"[ERROR] 快照缺失：{SNAPSHOT}", file=sys.stderr)
        return 2
    snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    if not LEDGER.exists():
        problems = check_snapshot_consistency(snap)
        if problems:
            for p in problems:
                print(f"[FAIL] {p}")
            print("快照自洽性被破坏——请恢复正确四态并附证据。", file=sys.stderr)
            return 1
        counts = snap.get("counts") or {}
        print(
            f"[OK] 历史台账已移除（6c97e4d），快照自洽：{snap['total']} 项，四态 {counts}"
        )
        return 0

    current = parse_ledger(LEDGER.read_text(encoding="utf-8"))
    problems: list[str] = []
    counts = Counter(current.values())
    if len(current) != snap["total"]:
        problems.append(f"总项数漂移：快照 {snap['total']} → 当前 {len(current)}")
    for state in STATES:
        if counts.get(state, 0) != snap["counts"].get(state, 0):
            problems.append(f"{state} 数漂移：快照 {snap['counts'].get(state, 0)} → 当前 {counts.get(state, 0)}")
    # 已过项 id 必须完全一致（这是最容易被偷改的字段）
    now_passed = sorted(k for k, v in current.items() if v == "已过")
    if now_passed != sorted(snap["passed_ids"]):
        problems.append(f"已过项 id 漂移：{snap['passed_ids']} → {now_passed}")

    if problems:
        for p in problems:
            print(f"[FAIL] {p}")
        print("台账四态发生变化——若为真实进展，请同步更新 snapshot 并附证据。", file=sys.stderr)
        return 1

    print(f"[OK] VERIFY 台账一致：{len(current)} 项，四态 {dict(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
