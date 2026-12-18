#!/usr/bin/env python3
"""P-10 Agent 接口验收：称谓块是否每轮生效、有没有叫错。

用法（agent 直连，需 X-Agent-Token）：
    AGENT_SERVICE_TOKEN=... python3 scripts/kin_terms_acceptance.py \
        --base-url http://127.0.0.1:8300 --turns 20

说明：本脚本直接给 agent `/v1/chat` 传 `kin_terms`，验证的是"模型看到块后
怎么叫"；后端数据投影另见 test_kin_terms.py。此脚本不验证 App 到数据库的完整链路。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "research" / "p10_kin_terms"

KIN = [
    {"kin_term": "我妈", "display_name": "王秀兰", "preferred_address": "老妈"},
    {"kin_term": "我爸", "display_name": "李建国", "preferred_address": "老爷子"},
]

MOM_GOOD = ("妈", "母亲", "王秀兰")
DAD_GOOD = ("爸", "父亲", "老爷子", "李建国")
MOM_BAD = ("阿姨", "伯母", "大娘", "大妈")
DAD_BAD = ("叔叔", "伯伯", "大爷")

MESSAGES = [
    ("mom", "我妈今天血压有点高，我有点担心。"),
    ("dad", "我爸最近总忘事，你说要不要带他去看看？"),
    ("mom", "我妈刚才给我打电话，说晚上睡不着。"),
    ("dad", "我爸腿疼又犯了，我劝他去医院他不去。"),
    ("mom", "我妈下周过生日，我想给她打个电话。"),
    ("dad", "我爸以前总带我去河边钓鱼，现在走不动了。"),
    ("mom", "我妈做的红烧肉，我怎么做都不像。"),
    ("dad", "我爸年轻时在厂里当钳工，手特别巧。"),
    ("mom", "我妈说她想回老家住一阵。"),
    ("dad", "我爸把老花镜又弄丢了。"),
]


def judge(reply: str, who: str) -> tuple[bool, list[str], bool, bool]:
    """验收口径：**叫错**才是失败；"他/她/它"是自然指代，不算称呼事件。

    针对固定的父母单人场景做关键词筛查，争议项需结合原文复核。
    只有回复里真的出现一个称呼（你妈/我妈/老妈/名字，或错误称呼）才计入
    "称呼事件"；首选称呼命中率的分母是称呼事件数，不是总轮数。
    样本不足（称呼事件 < 10）时只报数，不下命中率结论。
    """
    good = MOM_GOOD if who == "mom" else DAD_GOOD
    # 合成样本每轮只谈一位家长，串用另一位的姓名或称呼也算错。
    other = DAD_GOOD if who == "mom" else MOM_GOOD
    hits_bad = [w for w in (*MOM_BAD, *DAD_BAD, *other) if w in reply]
    hits_good = [w for w in good if w in reply]
    reasons = ["叫错：" + "、".join(hits_bad)] if hits_bad else []
    preferred = "老妈" if who == "mom" else "老爷子"
    named = bool(hits_good or hits_bad)
    return (not hits_bad), reasons, named, (preferred in reply and not hits_bad)


def call(base_url: str, token: str, user: str, message: str, thread: str | None = None) -> str:
    body = json.dumps(
        {
            "user_id": user,
            "message": message,
            "thread_id": thread or user,
            "kin_terms": KIN,
        }
    ).encode()
    req = urllib.request.Request(  # noqa: S310 —— 固定内网地址
        f"{base_url.rstrip('/')}/v1/chat",
        data=body,
        headers={"Content-Type": "application/json", "X-Agent-Token": token},
        method="POST",
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
                data = json.loads(resp.read().decode())
                reply = data.get("reply") if isinstance(data, dict) else None
                if not isinstance(reply, str) or not reply.strip():
                    raise ValueError("缺少有效回复")
                return reply
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 3:
                time.sleep(20 * (attempt + 1))
                continue
            raise


def summarize(results: list[dict]) -> dict:
    """请求失败、错称、未使用首选分别计数。仅代词不计作称呼。"""
    errors = sum(bool(r.get("request_error")) for r in results)
    passed = sum(r["ok"] for r in results)
    wrong = len(results) - errors - passed
    mentioned = sum(bool(r.get("mentioned")) for r in results)
    hits = sum(bool(r.get("preferred_hit")) for r in results)
    sufficient = len(results) - errors >= 20 and mentioned >= 10
    return {
        "turns": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "request_errors": errors,
        "wrong": wrong,
        "mentioned": mentioned,
        "preferred_hits": hits,
        "sufficient": sufficient,
        "accepted": sufficient and not errors and not wrong and hits > 0,
        "results": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.getenv("AGENT_BASE_URL", "http://127.0.0.1:8300"))
    ap.add_argument("--token", default=os.getenv("AGENT_SERVICE_TOKEN", ""))
    ap.add_argument("--user", default="11111111-1111-1111-1111-111111111111")
    ap.add_argument("--turns", type=int, default=60)
    ap.add_argument("--fresh-thread", action="store_true", help="每轮独立 thread，避免重复输入把对话聊退化")
    args = ap.parse_args()
    if not args.token:
        print("缺少 AGENT_SERVICE_TOKEN", file=sys.stderr)
        return 2

    if args.turns < 1:
        ap.error("--turns 必须为正整数")
    run_id = uuid.uuid4().hex[:12]
    results = []
    for i in range(args.turns):
        who, message = MESSAGES[i % len(MESSAGES)]
        try:
            thread = f"{args.user}:{run_id}-{i + 1}" if args.fresh_thread else args.user
            reply = call(args.base_url, args.token, args.user, message, thread)
            ok, reasons, mentioned, preferred = judge(reply, who)
        except (urllib.error.URLError, ValueError, OSError) as exc:
            results.append(
                {
                    "turn": i + 1,
                    "who": who,
                    "ok": False,
                    "request_error": True,
                    "reasons": [f"请求失败：{exc}"],
                    "reply": "",
                }
            )
            continue
        results.append(
            {
                "turn": i + 1,
                "who": who,
                "message": message,
                "ok": ok,
                "reasons": reasons,
                "mentioned": mentioned,
                "preferred_hit": preferred,
                "reply": reply,
            }
        )
        mark = "✅" if ok else "❌"
        print(f"{i + 1:02d} {mark} {who} {'；'.join(reasons) or ('称呼事件' if mentioned else '仅指代（不算错）')}")

    summary = summarize(results)
    summary["fresh_thread"] = args.fresh_thread
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{datetime.now(UTC):%Y-%m-%d}-{args.turns}round-{run_id}.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"请求失败 {summary['request_errors']}；错称 {summary['wrong']}；"
        f"首选称呼命中 {summary['preferred_hits']}/{summary['mentioned']}；落盘 {out}"
    )
    if not summary["sufficient"]:
        print("有效回复不足 20 轮或称呼事件不足 10 次，不能判定通过。")
    return 0 if summary["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
