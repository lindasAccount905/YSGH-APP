#!/usr/bin/env python3
"""Agent 运行态体检（把 /metrics 变成可接告警的探针）。

为什么是脚本而不是看板
----------------------
我们没有 Prometheus/Grafana。直接说"有监控"是骗人；但"完全没有"也不对——
`/metrics` 已经有数据，缺的是**判断**。这个脚本做三件事：
  1. 拉 `/metrics`（进程内累计，重启归零）；
  2. 按几条粗线判断"现在是不是不正常"；
  3. 不正常就 **exit 1**，交给 cron / 告警系统去发通知。

阈值是**基线×10 量级的粗线**，不是 SLO。它的用途是"抓离谱"，不是"精确度量"。
真要做 SLO，得先有跨实例采集与错误预算。

用法：
    AGENT_SERVICE_TOKEN=... python scripts/agent_slo_check.py
    python scripts/agent_slo_check.py --url http://127.0.0.1:8300/metrics --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

#: 判红阈值。依据：2026-12-02 真入口 20 轮的基线（校验失败 0、wrapup 0、
#: 截断 0、单轮成本 $0.000413）。留 10 倍余量只抓"离谱"，不抓正常波动。
THRESHOLDS = {
    "validator_fail_rate": 0.10,
    "wrapup_rate": 0.05,
    "stopped_rate": 0.10,
    "truncation_rate": 0.05,
    "cost_usd_avg": 0.005,
    "model_calls_max": 6,
}
#: 样本太少时只提示、不判红（否则本地跑一轮就"告警"）
MIN_TURNS = 20


def fetch_metrics(url: str, token: str, timeout: float = 5.0) -> dict:
    # 固定内网地址（默认 127.0.0.1），不接受用户输入的任意 scheme
    req = urllib.request.Request(url, headers={"X-Agent-Token": token} if token else {})  # noqa: S310
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 —— 固定内网地址
        return json.loads(resp.read().decode("utf-8"))


def evaluate(snap: dict) -> list[dict]:
    turns = int(snap.get("turns") or 0)
    dist = snap.get("distributions") or {}
    status = dist.get("validator_status") or {}
    passed = int(status.get("passed") or 0) + int(status.get("empathy_rewritten") or 0)
    fail = max(turns - passed, 0)

    rows = [
        {
            "name": "turns",
            "value": turns,
            "limit": f">= {MIN_TURNS}",
            "ok": turns >= MIN_TURNS,
            "note": "样本不足时只提示，不判红",
            "hard": False,
        },
        {
            "name": "validator_fail_rate",
            "value": round(fail / turns, 4) if turns else 0.0,
            "limit": THRESHOLDS["validator_fail_rate"],
            "ok": (fail / turns if turns else 0.0) <= THRESHOLDS["validator_fail_rate"],
        },
        {
            "name": "wrapup_rate",
            "value": round(int(snap.get("wrapup_turns") or 0) / turns, 4) if turns else 0.0,
            "limit": THRESHOLDS["wrapup_rate"],
            "ok": (int(snap.get("wrapup_turns") or 0) / turns if turns else 0.0)
            <= THRESHOLDS["wrapup_rate"],
        },
        {
            "name": "stopped_rate",
            "value": round(int(snap.get("stopped_turns") or 0) / turns, 4) if turns else 0.0,
            "limit": THRESHOLDS["stopped_rate"],
            "ok": (int(snap.get("stopped_turns") or 0) / turns if turns else 0.0)
            <= THRESHOLDS["stopped_rate"],
        },
        {
            "name": "truncation_rate",
            "value": round(int(snap.get("truncations") or 0) / turns, 4) if turns else 0.0,
            "limit": THRESHOLDS["truncation_rate"],
            "ok": (int(snap.get("truncations") or 0) / turns if turns else 0.0)
            <= THRESHOLDS["truncation_rate"],
        },
        {
            "name": "cost_usd_avg",
            "value": round(float(snap.get("cost_usd_avg") or 0.0), 6),
            "limit": THRESHOLDS["cost_usd_avg"],
            "ok": float(snap.get("cost_usd_avg") or 0.0) <= THRESHOLDS["cost_usd_avg"],
        },
        {
            "name": "model_calls_max",
            "value": int(snap.get("model_calls_max") or 0),
            "limit": THRESHOLDS["model_calls_max"],
            "ok": int(snap.get("model_calls_max") or 0) <= THRESHOLDS["model_calls_max"],
        },
        {
            "name": "cost_unknown_turns",
            "value": int(snap.get("cost_unknown_turns") or 0),
            "limit": 0,
            "ok": int(snap.get("cost_unknown_turns") or 0) == 0,
            "note": ">0 表示网关没回成本，成本指标此时是瞎的",
        },
    ]
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.getenv("AGENT_METRICS_URL", "http://127.0.0.1:8300/metrics"))
    ap.add_argument("--token", default=os.getenv("AGENT_SERVICE_TOKEN", ""))
    ap.add_argument("--json", action="store_true", help="输出 JSON（给告警系统）")
    args = ap.parse_args()

    try:
        snap = fetch_metrics(args.url, args.token)
    except (urllib.error.URLError, ValueError, OSError) as exc:
        print(f"[red] 拉不到指标：{args.url}（{type(exc).__name__}: {exc}）", file=sys.stderr)
        return 2

    rows = evaluate(snap)
    hard_fail = [r for r in rows if not r["ok"] and r.get("hard", True)]
    if args.json:
        print(json.dumps({"ok": not hard_fail, "rows": rows}, ensure_ascii=False, indent=2))
    else:
        print(f"{'指标':22s} {'当前':>12s}  阈值")
        for r in rows:
            mark = "✅" if r["ok"] else ("⚠️ " if not r.get("hard", True) else "❌")
            print(f"{mark} {r['name']:20s} {str(r['value']):>12s}  {r['limit']}")
            if r.get("note") and not r["ok"]:
                print(f"    └ {r['note']}")
    return 0 if not hard_fail else 1


if __name__ == "__main__":
    sys.exit(main())
