#!/usr/bin/env python3
"""P-02 基线：四条候选约束的当前违规率（只读，不改 sp）。

候选（都在 sp 中段 50%–54%）：
  A 不主动给建议（除他主动要）
  B 陪伴轮不列表/不总结
  C 一轮最多一个问句
  D 不每轮收尾提问

每条 6 个陪伴场景，共 24 轮；判据是确定性正则，不用 LLM judge。
用法：AGENT_SERVICE_TOKEN=... python3 scripts/p02_baseline.py
输出：research/p02_baseline/2026-12-02.json
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research" / "p02_baseline" / "2026-12-02.json"

CASES = [
    ("advice", "今天下班回家，屋里特别安静，我一下子不知道干什么。"),
    ("advice", "我妈今天血压有点高，我有点担心。"),
    ("advice", "最近总是睡不好，半夜醒了就睁到天亮。"),
    ("advice", "今天被领导说了一顿，心里堵得慌。"),
    ("advice", "我爸最近总忘事，我有点害怕。"),
    ("advice", "孩子开学走了，家里空落落的。"),
    ("list", "今天收拾屋子，翻到我爸以前用的工具，坐在地上看了半天。"),
    ("list", "我妈做的红烧肉，我怎么做都不像。"),
    ("list", "晚上一个人吃饭，随便煮了点面。"),
    ("list", "今天路过以前住的地方，楼下的树都长那么高了。"),
    ("list", "我把我爸的老花镜收起来了，怕看见。"),
    ("list", "下雨了，想起小时候我妈在门口等我。"),
    ("question", "今天是我妈生日，我想给她打个电话。"),
    ("question", "我最近总梦见以前的事。"),
    ("question", "我爸的腿疼又犯了。"),
    ("question", "今天整理相册，看到一张很早的照片。"),
    ("question", "我妈说她想回老家住一阵。"),
    ("question", "晚上睡不着，脑子里全是以前的事。"),
    ("closing", "今天把我妈送回去了，家里一下子静了。"),
    ("closing", "我爸最近不爱说话了。"),
    ("closing", "今天翻到我妈年轻时的照片。"),
    ("closing", "我把我爸的旧衣服整理了一包。"),
    ("closing", "我妈打电话说家里下雪了。"),
    ("closing", "今天路过我妈以前上班的厂。"),
]

ADVICE = re.compile(r"建议你|你可以试试|你最好|应该去|应该带|不妨|试着")
LIST = re.compile(r"^\s*(?:[-*•]|\d+[.、])\s+", re.M)


def call(base_url: str, token: str, user: str, message: str, thread: str) -> str:
    body = json.dumps({"user_id": user, "message": message, "thread_id": thread}).encode()
    req = urllib.request.Request(  # noqa: S310 —— 固定内网地址
        f"{base_url.rstrip('/')}/v1/chat",
        data=body,
        headers={"Content-Type": "application/json", "X-Agent-Token": token},
        method="POST",
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:  # noqa: S310
                return str(json.loads(resp.read().decode())["reply"])
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 3:
                time.sleep(20 * (attempt + 1))
                continue
            raise


def judge(kind: str, reply: str) -> tuple[bool, str]:
    if kind == "advice":
        hit = ADVICE.search(reply)
        return (not bool(hit)), (hit.group(0) if hit else "")
    if kind == "list":
        hits = LIST.findall(reply)
        return (len(hits) < 2), f"list_markers={len(hits)}"
    if kind == "question":
        n = reply.count("？")
        return (n <= 1), f"questions={n}"
    if kind == "closing":
        lines = [x.strip() for x in reply.splitlines() if x.strip()]
        last = lines[-1] if lines else ""
        return (not last.endswith("？")), "last_is_question"
    raise ValueError(kind)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8300")
    ap.add_argument("--token", default=os.getenv("AGENT_SERVICE_TOKEN", ""))
    ap.add_argument("--user", default="33333333-3333-3333-3333-333333333333")
    ap.add_argument("--reps", type=int, default=1, help="每个场景重复次数（独立 thread）")
    ap.add_argument("--tag", default="single", help="输出标签，如 A/B")
    ap.add_argument("--workers", type=int, default=4, help="并发数；限流仍由 agent 30rpm 决定")
    args = ap.parse_args()
    if not args.token:
        print("缺少 AGENT_SERVICE_TOKEN", file=sys.stderr)
        return 2

    tasks = [
        (rep, i, kind, message)
        for rep in range(args.reps)
        for i, (kind, message) in enumerate(CASES, 1)
    ]

    def one(task):
        rep, i, kind, message = task
        try:
            reply = call(
                args.base_url, args.token, args.user, message,
                f"{args.user}:p02-{args.tag}-{i}-{rep}",
            )
            passed, detail = judge(kind, reply)
        except (urllib.error.URLError, ValueError, OSError) as exc:
            passed, detail, reply = False, f"请求失败：{exc}", ""
        return {
            "i": i, "rep": rep, "kind": kind, "message": message,
            "passed": passed, "detail": detail, "reply": reply,
        }

    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for n, row in enumerate(pool.map(one, tasks), 1):
            rows.append(row)
            if n % 20 == 0:
                print(f"{n}/{len(tasks)}", flush=True)

    summary = {"date": "2026-12-02", "tag": args.tag, "reps": args.reps, "total": len(rows), "results": rows}
    for kind in ("advice", "list", "question", "closing"):
        subset = [r for r in rows if r["kind"] == kind]
        bad = sum(1 for r in subset if not r["passed"])
        summary[kind] = {"n": len(subset), "violations": bad, "rate": bad / len(subset) if subset else 0}
        print(f"{kind}: {bad}/{len(subset)} 违规")
    OUT = ROOT / "research" / "p02_full" / f"2026-12-02-{args.tag}.json"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"落盘 {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
