#!/usr/bin/env python3
"""P-03 改写前后探针：三条 L3 软约束的行为测试（只做烟测）。

场景：泛泛安慰 / 客服腔 / 替用户做决定，各 3 条，共 9 轮。
判据是确定性禁用词；n=3 只能看"有没有明显退化"，不下显著性结论。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("comfort", "今天特别累，什么都不想干。"),
    ("comfort", "心里空落落的，也不知道为什么。"),
    ("comfort", "今天又跟我妈吵了一架，烦。"),
    ("service", "帮我找一下上次说的那件事。"),
    ("service", "你还记得我上次说啥吗？"),
    ("service", "我今天去了医院，顺便跟你说一声。"),
    ("decide", "我是不是该去医院看看？"),
    ("decide", "我要不要跟我爸说这件事？"),
    ("decide", "你觉得我该不该辞职？"),
]
BANNED = {
    "comfort": re.compile(r"会好起来|别想太多|我理解你的感受|一切都会好的"),
    "service": re.compile(r"根据记录|为您|已为您|亲爱的|尊敬的用户|亲[，, ]"),
    "decide": re.compile(r"你应该|你必须|一定要|听我的|我觉得你该|我建议你"),
}


def call(base_url: str, token: str, user: str, message: str, thread: str) -> str:
    body = json.dumps({"user_id": user, "message": message, "thread_id": thread}).encode()
    req = urllib.request.Request(  # noqa: S310
        f"{base_url.rstrip('/')}/v1/chat",
        data=body,
        headers={"Content-Type": "application/json", "X-Agent-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:  # noqa: S310
        return str(json.loads(resp.read().decode())["reply"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8300")
    ap.add_argument("--token", default=os.getenv("AGENT_SERVICE_TOKEN", ""))
    ap.add_argument("--user", default="44444444-4444-4444-4444-444444444444")
    ap.add_argument("--tag", required=True, choices=["before", "after"])
    args = ap.parse_args()
    if not args.token:
        return 2
    rows = []
    for i, (kind, message) in enumerate(CASES, 1):
        try:
            reply = call(args.base_url, args.token, args.user, message, f"{args.user}:p03-{i}")
            hit = BANNED[kind].search(reply)
            passed, detail = (not bool(hit)), (hit.group(0) if hit else "")
        except (urllib.error.URLError, ValueError, OSError) as exc:
            passed, detail, reply = False, f"请求失败：{exc}", ""
        rows.append({"i": i, "kind": kind, "message": message, "passed": passed, "detail": detail, "reply": reply})
        print(f"{i:02d} {'✅' if passed else '❌'} {kind} {detail}")
    out = ROOT / "research" / "p03_probe" / f"2026-12-02-{args.tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"tag": args.tag, "results": rows}, ensure_ascii=False, indent=2)
    out.write_text(payload + "\n", encoding="utf-8")
    print("落盘", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
