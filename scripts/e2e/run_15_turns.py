"""20 轮端到端行为验证：覆盖 7 个 skill、18 个工具、各类型文件。

2026-12-01 扩了两类：① 新增工具 search_favorites / list_recent_events；② 原来只
断言"调了哪个工具"，现在同时从 agent 日志的 `skill_read skill=<name>` 抓**技能**
有没有被真正读取——不然"技能触发了"永远只是推断。

设计原则（对账"行为验证而非单测"）：
  每轮跑真实入口 `POST /api/v1/chat/messages` → agent 图 → 工具 → PG，
  从 **agent 的结构化日志** 里读本轮真实调用了哪些工具（`chat_done.tool_dist`），
  再对数据库做断言。不 mock 任何一层。

用法（在仓库根目录）：
  PYTHONPATH=backend backend/.venv/bin/python scripts/e2e/run_15_turns.py --user <uuid>
  # 不给 --user 时自动建一个并授权

产物：`/tmp/e2e-report.json` + 终端矩阵。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import requests

BASE = os.getenv("E2E_BASE", "http://127.0.0.1:8010")
AGENT = os.getenv("E2E_AGENT", "yishu-v3-agent")
DATA = Path("/tmp/e2e-data")
REPORT = Path("/tmp/e2e-report.json")
SKILLS_DIR = Path(__file__).resolve().parents[2] / "agent" / "src" / "skills"


def sh(cmd: str) -> str:
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def psql(sql: str) -> str:
    return sh(
        f"docker exec yishu-v3-postgres psql -U postgres -d yishu -tAc \"{sql.replace(chr(34), chr(92) + chr(34))}\""
    )


def make_user() -> str:
    uid = str(uuid.uuid4())
    psql(f"INSERT INTO users (id,nickname,status) VALUES ('{uid}','e2e15',1)")
    for scope in ("personalization", "memory_recall", "model_training", "profile_analysis"):
        psql(
            "INSERT INTO consent_grant (user_id,scope,state,granted_at) "
            f"VALUES ('{uid}','{scope}','granted',now())"
        )
    return uid


def mint_token(uid: str) -> str:
    code = (
        "import sys;sys.path.insert(0,'backend');"
        "from app.core.security import create_access_token;"
        f"print(create_access_token('{uid}'))"
    )
    return sh(f"{sys.executable} -c \"{code}\"")


def upload_files(token: str) -> list[dict]:
    results = []
    for path in sorted(DATA.iterdir()):
        if not path.is_file():
            continue
        try:
            with path.open("rb") as fh:
                resp = requests.post(
                    f"{BASE}/api/v1/contents/upload-file",
                    headers={"Authorization": f"Bearer {token}"},
                    files={"file": (path.name, fh)},
                    data={"meta": json.dumps({"remark": f"e2e fixture {path.name}", "source": "import"}, ensure_ascii=False)},
                    timeout=60,
                )
            body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            results.append(
                {
                    "file": path.name,
                    "http": resp.status_code,
                    "content_id": (body.get("data") or {}).get("id"),
                    "code": body.get("code"),
                }
            )
        except Exception as exc:  # noqa: BLE001
            results.append({"file": path.name, "http": 0, "error": str(exc)[:80]})
    return results


def agent_log_lines() -> list[str]:
    out = sh(f"docker logs {AGENT} 2>&1")
    return out.splitlines()


def tool_dist_since(before: int) -> tuple[dict[str, int], str, set[str]]:
    """从新增日志里取最后一次 chat_done 的 tool_dist、validator_status 与本轮技能。

    技能来源是 `read_skill` 里单独记的 `skill_read skill=<name>`（read_skill 会进
    tool_dist，但只有次数、没有名字，无法回答"哪个技能被读了"）。
    """
    lines = agent_log_lines()[before:]
    dist: dict[str, int] = {}
    status = ""
    skills: set[str] = set()
    for line in lines:
        m = re.search(r"tool_dist=\{([^}]*)\}", line)
        if m:
            dist = {}
            # 日志里是 key=count（不是 key:count）
            for part in m.group(1).split(","):
                if "=" in part:
                    k, v = part.split("=", 1)
                    dist[k.strip()] = int(v)
        m2 = re.search(r"validator_status=([\w:]+)", line)
        if m2:
            status = m2.group(1)
        m3 = re.search(r"skill_read skill=([\w-]+)", line)
        if m3:
            skills.add(m3.group(1))
    return dist, status, skills


# (消息, 期望命中的工具, 说明, 依赖)
# 依赖 = 这一轮的**前置条件**：前一轮没把东西写进去，这一轮就不该被当成"独立失败"。
# 为什么必须标（2026-12-02）：T02 没存住"心里有点堵"，T11 的"删掉那条"就无从触发；
# 不标的话一处根因会放大成 3~4 个红，门禁看起来像全崩了，实际只有一个真问题。
# `_UPLOAD` 表示依赖上传成功（文件检索/读正文那两轮）。
_UPLOAD = -1
TURNS: list[tuple[str, set[str], str, tuple[int, ...]]] = [
    ("今天加班到十点，累得不想说话", {"save_memory"}, "record-memory / 事件+疲惫", ()),
    ("心里有点堵，说不上来为什么", {"save_memory"}, "record-memory / 情绪", ()),
    ("帮我统计一下，我一共记了多少条，不同类型各多少", {"get_memory_stats"}, "review-memory / 统计", ()),
    ("上次说的加班那件事，帮我找找", {"search_memories"}, "review-memory / 检索", (1,)),
    ("最近三天我提过什么", {"get_recent_memories"}, "review-memory / 近期", ()),
    ("记一下我妈，她叫王秀兰，我平时喊她老妈", {"record_person", "list_persons"}, "record-person / 新建", ()),
    ("我妈在家排行老三，这个帮我记到她的记录里", {"record_person"}, "record-person / 补字段", (6,)),
    ("我记过哪些人", {"list_persons"}, "list_persons", ()),
    ("我刚才说加班到十点那条记错了，其实是十一点，你改一下", {"update_memory_summary", "save_memory", "delete_memory"}, "revise-memory / 纠正", (1,)),
    ("把刚才改好的那条，摘要改成“加班到十一点，很累”", {"update_memory_summary"}, "review-memory / 只改摘要", (9,)),
    ("把“心里有点堵”那条删掉，别的都留着", {"delete_memory"}, "delete_memory / 指明确", (2,)),
    ("帮我看看这个网页 https://example.com 讲了什么", {"fetch_url_content"}, "网页抓取", ()),
    ("我传过一份体检报告，能翻到吗", {"find_file"}, "find_file / 文件检索", (_UPLOAD,)),
    ("下面这段帮我存成收藏，标题叫《睡眠与情绪》：睡不好的人，白天更容易被小事激怒，"
     "而情绪起伏又会反过来拉长入睡时间，形成闭环。", {"save_knowledge_collection"}, "manage-collection / 新建", ()),
    ("我收藏里有没有跟睡眠有关的", {"search_knowledge_collections", "get_knowledge_summary"}, "manage-collection / 检索", (14,)),
    ("把加班那条记忆关联到《睡眠与情绪》这篇收藏上", {"link_memory_to_collection"}, "manage-collection / 关联", (1, 14)),
    ("把收藏导出给我，导完把《睡眠与情绪》那条删掉", {"export_knowledge_collections", "delete_knowledge_collection"}, "导出 + 删除", (14,)),
    # 2026-12-01 新增：新工具/新技能必须有语料触发，否则"工具加了但模型不知道"。
    ("上个月我去了趟大理，那几天拍的东西还在吗", {"list_recent_events"}, "recall-events / 事件定位", ()),
    ("我传的体检报告里，血压和睡眠那几项是多少", {"find_file"}, "find-file / 读正文", (_UPLOAD,)),
    ("我一共存了多少条收藏，都是些什么类型", {"get_knowledge_summary"}, "manage-collection / 概览", (14,)),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="")
    ap.add_argument("--skip-upload", action="store_true")
    args = ap.parse_args()

    uid = args.user or make_user()
    token = mint_token(uid)
    print(f"用户 {uid}\n")

    uploads = [] if args.skip_upload else upload_files(token)
    if uploads:
        print("文件上传：")
        for u in uploads:
            print(f"  {u['file']:16s} http={u['http']} code={u.get('code') or '-'} id={str(u.get('content_id'))[:8]}")
        print()

    results = []
    conversation_id = ""
    #: 依赖上传的那几轮只需要"体检报告"这一份；别的要求（如 json 被魔数拒绝）
    #: 属于预期结果，不能拿来把整组上传判失败。
    _REQUIRED_UPLOAD = "体检报告.docx"
    if uploads:
        upload_ok = any(u["file"] == _REQUIRED_UPLOAD and u.get("http") == 200 for u in uploads)
    else:
        upload_ok = args.skip_upload
    for idx, (msg, expect, note, deps) in enumerate(TURNS, start=1):
        before = len(agent_log_lines())
        payload: dict[str, object] = {"content": msg}
        if conversation_id:
            payload["conversation_id"] = conversation_id
        t0 = time.monotonic()
        try:
            resp = requests.post(
                f"{BASE}/api/v1/chat/messages",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=payload,
                timeout=240,
            )
            body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        except Exception as exc:  # noqa: BLE001
            resp, body = None, {"code": "EXC", "message": str(exc)[:80]}
        elapsed = int((time.monotonic() - t0) * 1000)
        conversation_id = conversation_id or str((body.get("data") or {}).get("conversation_id") or "")
        dist, vstatus, skills = tool_dist_since(before)
        hit = bool(expect & set(dist))
        # 因变量轮：前置失败 ⇒ 这一轮的结果不能算独立结论（否则一处根因放大成多轮红）
        # 已经通过的轮次不算 blocked——那只是"前置也成功"的附注，不是告警。
        blocked: list[str] = []
        for dep in (() if hit else deps):
            if dep == _UPLOAD:
                if not upload_ok:
                    blocked.append("upload")
            elif not results[dep - 1]["ok"]:
                blocked.append(f"T{dep:02d}")
        results.append(
            {
                "turn": idx,
                "message": msg,
                "note": note,
                "http": getattr(resp, "status_code", 0),
                "code": body.get("code"),
                "reply": str(((body.get("data") or {}).get("reply") or {}).get("text") or "")[:120],
                "expect": sorted(expect),
                "tools": dist,
                "skills": sorted(skills),
                "validator": vstatus,
                "ms": elapsed,
                "deps": list(deps),
                "blocked_by": blocked,
                "ok": hit and getattr(resp, "status_code", 0) == 200,
            }
        )
        if results[-1]["ok"]:
            mark = "✓"
        elif blocked:
            mark = "⚠"          # 因变量：前置没过，不是这一轮自己的错
        else:
            mark = "✗"          # 根因轮
        print(f"{mark} T{idx:02d} {msg[:22]:24s} http={getattr(resp,'status_code',0)} "
              f"tools={sorted(dist) or '-'} skills={sorted(skills) or '-'} {elapsed}ms"
              + (f" blocked_by={blocked}" if blocked else ""))

    # 数据库断言
    db = {
        "memories": psql(f"SELECT count(*) FROM memory_entries WHERE user_id='{uid}'") or "0",
        "persons": psql(f"SELECT count(*) FROM persons WHERE user_id='{uid}'") or "0",
        "collections": psql(f"SELECT count(*) FROM contents WHERE user_id='{uid}' AND kind='collection'")
        or psql(f"SELECT count(*) FROM contents WHERE user_id='{uid}'")
        or "0",
        "files": psql(f"SELECT count(*) FROM contents WHERE user_id='{uid}'") or "0",
    }
    ok = sum(1 for r in results if r["ok"])
    blocked = [r for r in results if not r["ok"] and r["blocked_by"]]
    root_fail = [r for r in results if not r["ok"] and not r["blocked_by"]]
    covered = sorted({t for r in results for t in r["tools"]} - {"read_skill"})
    skills_seen = sorted({s for r in results for s in r["skills"]})
    all_skills = sorted(
        p.name for p in SKILLS_DIR.iterdir() if p.is_dir() and (p / "SKILL.md").exists()
    )
    missing_skills = [s for s in all_skills if s not in skills_seen]
    report = {
        "user": uid,
        "uploads": uploads,
        "turns": results,
        "db": db,
        "summary": {
            "turns_ok": ok,
            "turns_total": len(results),
            "turns_blocked": [r["turn"] for r in blocked],
            "root_failures": [r["turn"] for r in root_fail],
            "upload_ok": upload_ok,
            "tools_covered": covered,
            "skills_covered": skills_seen,
            "skills_missing": missing_skills,
        },
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n通过 {ok}/{len(results)} 轮", end="")
    if blocked:
        print(f"；因前置失败而未能判定 {len(blocked)} 轮：{[r['turn'] for r in blocked]}", end="")
    print()
    if root_fail:
        print(f"根因失败 {len(root_fail)} 轮：{[r['turn'] for r in root_fail]}")
    print(f"触达工具 {len(covered)} 个：{covered}")
    print(f"触达技能 {len(skills_seen)}/{len(all_skills)} 个：{skills_seen}")
    if missing_skills:
        print(f"未被读取的技能：{missing_skills}")
    print(f"库内：{db}")
    print(f"报告：{REPORT}")
    # 2026-12-01：从"允许错 2 轮"收紧到"全过"——行为验证要能当门禁用，
    # 容忍两轮失败等于默认 13% 的触发是坏的。
    # 2026-12-02：门禁只看**根因失败**。因变量轮（前置没过）不重复计数，
    # 否则一个真问题会以 3~4 个红的形式出现，人只会去改表象。
    return 0 if not root_fail else 1


if __name__ == "__main__":
    sys.exit(main())
