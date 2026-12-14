"""#20 `list_recent_events`：把"事件"这个锚点交给 agent（2026-12-01）。

缺口：`api/chat.py` / `services/external/agent.py` 此前没有 event 概念，agent 工具里
也没有任何事件读取能力。用户说"上次那趟旅行""那天拍的照片"，模型只能在记忆条目里
瞎猜，猜不到就编。这里补一个**只做定位**的只读工具。

边界（与 find_file 同一套纪律）：
  · 只回 event_id / 标题 / 开始时间 / 成员条数 / 状态，不回事件正文、不回原图；
  · 一次最多 100 条、默认最近 30 天，绝不把整段时间轴灌进上下文；
  · 三态按态说话：服务不可用就如实说，不编事件。
"""

from __future__ import annotations

import json
from typing import Any

from langchain.tools import tool

from clients.backend_client import (
    BackendContractError,
    BackendResponse,
    BackendUnavailable,
    get_backend_client,
)

# backend 可能回更多字段；只投影定位需要的这几个，其余（尤其正文/图片）不进上下文。
_EVENT_FIELDS: frozenset[str] = frozenset({"event_id", "title", "start_time", "item_count", "status"})


def _project_events(raw_items: Any) -> list[dict[str, Any]]:
    """只保留定位字段，丢弃非字典项；不编造空事件。"""
    if not isinstance(raw_items, list):
        return []
    items: list[dict[str, Any]] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        projected = {key: raw.get(key) for key in _EVENT_FIELDS if key in raw}
        if projected.get("event_id"):
            items.append(projected)
    return items


@tool
def list_recent_events(days: int = 30, limit: int = 20) -> str:
    """列出用户最近的事件（应用按时间/地点/内容归成的"一趟旅行""一场聚会"）。
    用户用的是口语线索（「上个月那趟」「那天」「去年生日」）而不是具体日期时，
    先 `read_skill('recall-events')`——里面有把口语落到某个事件的步骤与停手条件。

    什么时候用：用户用**口语指代过去的一段经历**时先用它定位——
    「上次那趟旅行」「那天拍的照片」「我上个月去大理那次」。
    它只回 event_id / 标题 / 开始时间 / 成员条数，**不返回事件内容**；
    拿到 event_id 后，再用事件项接口看这个事件里具体有哪些条目/照片，
    需要文件名或正文再用 find_file。

    不要用它回答"我以前说过什么"——那是翻记忆（search_memories）；
    也不要把它当成心理状态或情绪的推断依据，只按返回的标题和时间说话。

    Args:
        days: 回看最近多少天，默认 30，范围 1-365。
        limit: 返回条数，默认 20，最大 100（服务端硬上限）。

    Returns:
        JSON：{status, success, events: [{event_id,title,start_time,item_count,status}], message}。
        `status="empty"` + `success=true` = **调用成功、这段时间确实没有事件**；
        只有服务不可用才是 `success=false`。两者不要混：把"没事件"当失败会让模型
        说"服务坏了"，或者干脆编一趟旅行。
    """
    try:
        response: BackendResponse = get_backend_client().list_recent_events(
            days=max(1, min(int(days), 365)),
            limit=max(1, min(int(limit), 100)),
        )
    except (BackendUnavailable, BackendContractError):
        return json.dumps(
            {
                "status": "unavailable",
                "success": False,
                "events": [],
                "message": "事件服务暂不可用，请稍后重试；不要说成「你没有事件」",
            },
            ensure_ascii=False,
        )
    data = response.data if isinstance(response.data, dict) else {}
    events = _project_events(data.get("items"))
    if not events:
        # 空结果不是失败（与其他工具同口径：success 表示"调用成不成功"，
        # 有没数据看 status/items）。否则模型会把"没找到事件"说成"服务异常"。
        return json.dumps(
            {
                "status": "empty",
                "success": True,
                "events": [],
                "days": data.get("days", days),
                "total": 0,
                # D-003：说清"是什么状态"，不用"不要编"去堵。状态本身就是答案。
                "message": (
                    "这段时间确实没有事件。可以把 days 放大一档再试一次；"
                    "第二次还是空就告诉他没找到，问一句大概月份或同行的人。"
                ),
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "status": "ok",
            "success": True,
            "events": events,
            "days": data.get("days", days),
            "total": len(events),
            "message": (
                "这些是应用归成的事件（只有标题/时间/条数）。"
                "要回答「那天怎么样」需按 event_id 再看事件项；"
                "status=draft 表示还没确认，转述时留余地。"
            ),
        },
        ensure_ascii=False,
    )
