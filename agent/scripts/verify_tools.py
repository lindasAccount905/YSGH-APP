"""18 个工具逐个真调一遍（在 agent 容器内跑，带真实 user 上下文）。

用途：改完工具/客户端后，确认每个工具都还能"通到后端并拿到合理状态"，而不是只有单测绿。

用法：
  docker cp agent/scripts/verify_tools.py yishu-v3-agent:/app/verify_tools.py
  docker exec -e VUSER=<真实 user uuid> yishu-v3-agent \
      sh -c 'cd /app && PYTHONPATH=src .venv/bin/python verify_tools.py'

**关于 save_memory 的 `evidence_required`（不是缺陷）**：
`save_memory` 的 entry_id 必须由后端在**落库消息之后注入的 message_id** 派生
（`_entry_id_for(content, user_id, message_id)`），这是防伪造锚点的设计。
本脚本直调工具、拿不到真实 message_id，所以它会返回 `rejected/evidence_required`。
要验"记忆能落库"，必须走真实入口：
  backend `/api/v1/chat/messages` → 落消息 → 注入 message_id → agent → save_memory。
脚本仍会调它一次，就是为了确认"缺锚点时确实拒绝"，而不是偷偷写入。
"""

from __future__ import annotations

import json
import os
import sys

USER = os.environ["VUSER"]
MSG = os.environ.get("VMSG") or "verify-message-0001"

from yishu.context import new_context, request_context  # noqa: E402

request_context.set(new_context(method="verify", user_id=USER, message_id=MSG))

from tools.event_tools import list_recent_events  # noqa: E402
from tools.favorite_tools import search_favorites  # noqa: E402
from tools.file_tools import find_file  # noqa: E402
from tools.memory_tools import (  # noqa: E402
    delete_memory,
    get_knowledge_summary,
    get_memory_stats,
    get_recent_memories,
    save_knowledge_collection,
    save_memory,
    search_knowledge_collections,
    search_memories,
    update_memory_summary,
)
from tools.person_tools import list_persons, record_person  # noqa: E402
from tools.url_fetch_tools import (  # noqa: E402
    delete_knowledge_collection,
    export_knowledge_collections,
    fetch_url_content,
    link_memory_to_collection,
)

results: list[tuple[str, str, str]] = []
# D-021：把每个工具的**返回原文**录下来，供离线回放做结构契约检查
PAYLOADS: dict[str, object] = {}


def run(name: str, fn, /, **kw):
    """调一个工具，打印并记录：状态 + 关键字段（不打印全文）。"""
    try:
        # @tool 装饰后是 StructuredTool，取底层函数
        target = getattr(fn, "func", fn)
        raw = target(**kw)
        data = json.loads(raw) if isinstance(raw, str) and raw.strip().startswith("{") else raw
        if isinstance(data, dict):
            PAYLOADS[name.split("(")[0]] = data
            # list_persons 这类老工具只回 items/suppressed、没有 status 字段：
            # 按条数补一个可读状态，别在汇总里显示成 "?"（"?" 会被误读成未知故障）。
            if data.get("status"):
                status = data["status"]
            elif "success" in data:
                status = "ok" if data["success"] else "failed"
            elif isinstance(data.get("items"), list):
                status = "ok" if data["items"] else "empty"
            else:
                status = "?"
            extra = ""
            for k in (
                "entry_id",
                "collection_id",
                "person_id",
                "total_memories",
                "soft",
                "superseded_by",
                "url",
                "count",
                "reason",
                "total",
            ):
                if k in data and data[k] not in (None, "", 0):
                    extra += f" {k}={str(data[k])[:36]}"
            if "success" in data:
                extra += f" success={data['success']}"
            if isinstance(data.get("items"), list) or isinstance(data.get("events"), list):
                n = len(data.get("items") or data.get("events") or [])
                extra += f" items={n}"
            results.append((name, str(status), extra.strip()))
            print(f"[OK ] {name:34s} status={status}{(' ' + extra) if extra else ''}")
        else:
            PAYLOADS.setdefault(name.split("(")[0], {"raw": str(raw)[:400]})
            results.append((name, "raw", str(raw)[:40]))
            print(f"[OK ] {name:34s} (非 JSON 返回) {str(raw)[:60]}")
        return data
    except Exception as exc:  # noqa: BLE001
        results.append((name, "EXC", f"{type(exc).__name__}: {exc}"))
        print(f"[ERR] {name:34s} {type(exc).__name__}: {str(exc)[:120]}")
        return None


print(f"user={USER} message={MSG}\n" + "-" * 78)

# ── 记录族 ──────────────────────────────────────────────
m1 = run(
    "save_memory", save_memory, content="今天加班到十点，累得不想说话", category="事件", mood="疲惫", topics=["工作"]
)
entry_id = (m1 or {}).get("entry_id", "")

m2 = run(
    "save_memory(重复，验幂等)",
    save_memory,
    content="今天加班到十点，累得不想说话",
    category="事件",
    mood="疲惫",
    topics=["工作"],
)

run("search_memories", search_memories, query="加班")
run("get_recent_memories", get_recent_memories, days=7, limit=5)
run("get_memory_stats", get_memory_stats)

if entry_id:
    run("update_memory_summary", update_memory_summary, entry_id=entry_id, summary="加班到十点，很累")
    m3 = run(
        "save_memory(用于替代)",
        save_memory,
        content="其实那天是加班到十一点",
        category="事件",
        mood="疲惫",
        topics=["工作"],
    )
    new_id = (m3 or {}).get("entry_id", "")
    run("delete_memory", delete_memory, entry_id=entry_id, superseded_by=new_id or None)
else:
    print("[SKIP] update/delete：上一步没拿到 entry_id")

# ── 收藏族 ──────────────────────────────────────────────
c1 = run(
    "save_knowledge_collection",
    save_knowledge_collection,
    content="一篇关于睡眠与情绪的文章正文。" * 3,
    content_type="文章",
    title="睡眠与情绪",
    topics=["健康"],
    mood="平静",
)
cid = (c1 or {}).get("collection_id")

run("search_knowledge_collections", search_knowledge_collections, query="睡眠")
run("get_knowledge_summary", get_knowledge_summary, days=30)

if entry_id and cid:
    run(
        "link_memory_to_collection",
        link_memory_to_collection,
        collection_id=int(cid),
        memory_id=(m3 or {}).get("entry_id") or entry_id,
    )
else:
    print("[SKIP] link：缺 entry_id 或 collection_id")

run("export_knowledge_collections", export_knowledge_collections)

# ── 网页族 ──────────────────────────────────────────────
run("fetch_url_content", fetch_url_content, url="https://example.com")

# ── 文件族 ──────────────────────────────────────────────
run("find_file", find_file, query="体检报告")
# #14：include_text 是 2026-12-01 新加的能力，必须验证"真能拿到正文且被截断"，
# 只验元数据等于没验。
run("find_file(include_text)", find_file, query="体检报告", include_text=True)
# #50 / #20：两个新工具（App 收藏 / 事件定位）也要各真调一次。
run("search_favorites", search_favorites, query="")
run("list_recent_events", list_recent_events, days=30, limit=10)

# ── 人物族 ──────────────────────────────────────────────
run("list_persons", list_persons)
p1 = run(
    "record_person(create)", record_person, display_name="王秀兰", kin_term="老妈", relation="family", mode="create"
)
run(
    "record_person(同名→exists)",
    record_person,
    display_name="王秀兰",
    kin_term="老妈",
    relation="family",
    mode="create",
)
if (p1 or {}).get("person_id"):
    run("record_person(update)", record_person, person_id=p1["person_id"], mode="update", kin_term="妈妈")

if cid:
    run("delete_knowledge_collection", delete_knowledge_collection, collection_id=int(cid))

# D-021：录下来给离线回放用。结构契约检查（check_tool_result）读的就是这份文件。
rec = os.environ.get("VRECORD", "")
if rec:
    import pathlib as _p

    _p.Path(rec).parent.mkdir(parents=True, exist_ok=True)
    _p.Path(rec).write_text(json.dumps(PAYLOADS, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"工具返回已录制：{rec}（{len(PAYLOADS)} 个工具）")

print("-" * 78)
bad = [r for r in results if r[1] in {"EXC", "rejected", "unavailable", "?"}]
print(f"总计 {len(results)} 次调用；异常/拒绝 {len(bad)} 条")
for name, st, extra in bad:
    print(f"  ! {name} → {st} {extra[:90]}")
sys.exit(0 if not bad else 1)
