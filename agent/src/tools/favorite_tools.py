"""#50 `search_favorites`：搜 **App 侧收藏**（2026-12-01）。

缺口：App 的收藏落在 `contents.extra.favorite_at`（`app/api/contents/favorites.py`），
而 agent 原来的 `search_knowledge_collections` 查的是 `knowledge_collections` 表——
两个存储域。用户说"我收藏过的""我存的那些公众号文章"，agent 搜的是另一个域，
自然搜不到。本工具只读 App 收藏，不写、不删。

边界：只回 content_id / 类型 / 文件名 / 收藏时间 / **单行摘要（≤200 字）**；
敏感条目只回 id 和时间，摘要为空（提示敏感，不展开）。上限 50 条。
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

_FAVORITE_FIELDS: frozenset[str] = frozenset(
    {"content_id", "content_type", "file_name", "favorite_at", "text_snippet", "sensitive", "has_text"}
)


def _project_favorites(raw_items: Any) -> list[dict[str, Any]]:
    """只保留摘要字段；没有 content_id 的脏项丢弃（不编造条目）。"""
    if not isinstance(raw_items, list):
        return []
    items: list[dict[str, Any]] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        projected = {key: raw.get(key) for key in _FAVORITE_FIELDS if key in raw}
        if projected.get("content_id"):
            items.append(projected)
    return items


@tool
def search_favorites(query: str = "", limit: int = 20) -> str:
    """搜用户**在 App 里星标收藏的内容**（不是 agent 的 knowledge_collections）。

    什么时候用：用户说「我收藏过的」「我存的那篇」「星标里的文章」——
    先搜这里。**不要**用 search_knowledge_collections 找 App 收藏：那是另一个域，
    搜不到；反过来，用户说"你帮我存的收藏/知识库"才用 knowledge_collections。

    返回每条收藏的 content_id、类型、收藏时间和正文摘要（≤200 字），
    只够认出是哪一条；要看全文或总结，再用 find_file（需要正文时 include_text=True）。
    摘要为空且 sensitive=true 表示这条被标为敏感，只提"有一条敏感收藏"，不展开内容。
    不带关键词时按收藏时间倒序列表，用来回答"我最近收藏了什么"。

    Args:
        query: 在收藏正文里匹配的关键词（如"大理""理财"）；空 = 最近收藏。
        limit: 返回条数，默认 20，最大 50。

    Returns:
        JSON：{status, success, favorites: [...], total, message}。
        `status="empty"` + `success=true` = **调用成功、确实没有匹配**（照实说没收藏过）；
        只有服务不可用才是 `success=false`。两者不要混：把"没数据"当失败会让模型
        重试或说"服务坏了"。
    """
    try:
        response: BackendResponse = get_backend_client().search_favorites(
            query=query, limit=max(1, min(int(limit), 50))
        )
    except (BackendUnavailable, BackendContractError):
        return json.dumps(
            {
                "status": "unavailable",
                "success": False,
                "favorites": [],
                "message": "收藏服务暂不可用，请稍后重试；不要说成「你没有收藏」",
            },
            ensure_ascii=False,
        )
    data = response.data if isinstance(response.data, dict) else {}
    favorites = _project_favorites(data.get("items"))
    if not favorites:
        # 空结果不是失败：调用是成功的，只是没有匹配。`success=false` 只留给
        # 服务异常（上面的 except 分支）——否则模型会把"没收藏过"说成"服务坏了"。
        return json.dumps(
            {
                "status": "empty",
                "success": True,
                "favorites": [],
                "total": 0,
                "message": "这个用户名下没有匹配的 App 收藏，可以如实说没收藏过/没匹配上",
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "status": "ok",
            "success": True,
            "favorites": favorites,
            "total": len(favorites),
            "message": ("这些是 App 里的星标收藏（只有摘要）。摘要为空或 sensitive=true 的条目不要展开内容。"),
        },
        ensure_ascii=False,
    )
