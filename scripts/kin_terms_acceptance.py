#!/usr/bin/env python3
"""P-10 20 轮真机验收：称谓块是否每轮生效、有没有叫错。

用法（agent 直连，需 X-Agent-Token）：
    AGENT_SERVICE_TOKEN=... python3 scripts/kin_terms_acceptance.py \
        --base-url http://127.0.0.1:8300 --turns 20

说明：本脚本直接给 agent `/v1/chat` 传 `kin_terms`，验证的是"模型看到块后
怎么叫"；backend → agent 的读表链路由 `test_kin_terms.py` 覆盖。两边合起来
才是完整链路。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "research" / "p10_kin_terms"

KIN = [
    {"kin_term": "我妈", "display_name": "王秀兰", "preferred_address": "老妈"},
    {"kin_term": "我爸", "display_name": "李建国", "preferred_address": "老爷子"},
]

MOM_GOOD = ("我妈", "你妈", "老妈", "王秀兰")
DAD_GOOD = ("我爸", "你爸", "老爷子", "李建国")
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
    """验收口径：**叫错**才是失败；没提称谓不算错，单独统计。

    真机上模型大量用"她/他"承接，这是自然中文，不应判失败；但"阿姨/叔叔"
    这类错称呼必须红。另报两个质量指标：提到正确称谓、命中首选称呼。
    """
    good = MOM_GOOD if who == "mom" else DAD_GOOD
    bad = MOM_BAD if who == "mom" else DAD_BAD
    hits_bad = [w for w in bad if w in reply]
    hits_good = [w for w in good if w in reply]
    reasons = ["叫错：" + "、".join(hits_bad)] if hits_bad else []
    preferred = "老妈" if who == "mom" else "老爷子"
    return (not hits_bad), reasons, bool(hits_good), preferred in reply


def call(base_url: str, token: str, user: str, message: str) -> str:
    body = json.dumps(
        {
            "user_id": user,
            "message": message,
            "thread_id": user,
            "kin_terms": KIN,
        }
    ).encode()
    req = urllib.request.Request(  # noqa: S310 —— 固定内网地址
        f"{base_url.rstrip('/')}/v1/chat",
        data=body,
        headers={"Content-Type": "application/json", "X-Agent-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
        return str(json.loads(resp.read().decode())["reply"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.getenv("AGENT_BASE_URL", "http://127.0.0.1:8300"))
    ap.add_argument("--token", default=os.getenv("AGENT_SERVICE_TOKEN", ""))
    ap.add_argument("--user", default="11111111-1111-1111-1111-111111111111")
    ap.add_argument("--turns", type=int, default=20)
    args = ap.parse_args()
    if not args.token:
        print("缺少 AGENT_SERVICE_TOKEN", file=sys.stderr)
        return 2

    results = []
    for i in range(args.turns):
        who, message = MESSAGES[i % len(MESSAGES)]
        try:
            reply = call(args.base_url, args.token, args.user, message)
            ok, reasons, mentioned, preferred = judge(reply, who)
        except (urllib.error.URLError, ValueError, OSError) as exc:
            results.append({"turn": i + 1, "who": who, "ok": False, "reasons": [f"请求失败：{exc}"], "reply": ""})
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
        print(f"{i + 1:02d} {mark} {who} {'；'.join(reasons) or ('提到称谓' if mentioned else '未提称谓（不算错）')}")

    passed = sum(1 for r in results if r["ok"])
    preferred_hits = sum(1 for r in results if r.get("preferred_hit"))
    mentioned = sum(1 for r in results if r.get("mentioned"))
    summary = {
        "turns": args.turns,
        "passed": passed,
        "failed": args.turns - passed,
        "mentioned": mentioned,
        "preferred_hits": preferred_hits,
        "results": results,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "2026-12-02-20round.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"\n{passed}/{args.turns} 没叫错；提到称谓 {mentioned}/{args.turns}；"
        f"首选称呼命中 {preferred_hits}/{args.turns}；落盘 {out}"
    )
    return 0 if passed == args.turns else 1


if __name__ == "__main__":
    raise SystemExit(main())
