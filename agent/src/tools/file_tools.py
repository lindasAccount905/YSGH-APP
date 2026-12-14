"""D1 `find_file` 工具 + C2 Markdown 拼装（T3 · 2026-11-27）。

硬约束：
  · Agent **不把文件正文/字节读进模型上下文** —— 只把 backend 回的卡片元数据
    原样交给模型，由客户端渲染可点开的卡片。
  · 签票/原件取回必须 HTTP（agent 进程禁 import COS client）。
  · 三态按态说话：not_found / rejected / unavailable；backend 挂了不给空结果。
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


def build_collection_markdown(rows: list[dict[str, Any]]) -> str:
    """C2 历史拼装：按 content_type 分组拼 Markdown（标题 / 来源 / 正文 / 主题）。

    ⚠️ 2026-11-28 起导出流程已改为 backend 按 user 重查收藏并本地拼装 + 签名
    （见 `export_knowledge_collections`），agent 侧**不再调用本函数**。保留仅为
    历史审计/单测追溯其分组格式，勿在新代码里重新接回导出链。
    """
    if not rows:
        raise ValueError("收藏为空，没有可导出的内容")

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        kind = str(row.get("content_type") or "其他")
        grouped.setdefault(kind, []).append(row)

    lines: list[str] = ["# 我的收藏", ""]
    for kind, items in grouped.items():
        lines.append(f"## {kind}")
        lines.append("")
        for item in items:
            lines.append(f"### {item.get('title') or '（无标题）'}")
            source = str(item.get("source") or "").strip()
            if source:
                lines.append(f"- 来源：{source}")
            topics = item.get("topics")
            if isinstance(topics, list) and topics:
                lines.append("- 主题：" + "、".join(str(t) for t in topics))
            lines.append("")
            lines.append(str(item.get("content") or "").strip())
            lines.append("")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


# 与 backend file_cards.build_card 的输出字段一一对应；其余字段（尤其
# text/content/raw/bytes/data 等正文/字节）一律不透传给模型——纵深防御，
# 不因 backend 是"自己人"就信任它回包的形状。
# #14（2026-12-01）：text/text_chars/truncated/text_status 仅在显式
# include_text=True 时由 backend 返回；白名单放开这四个，其余正文类字段仍丢弃。
_CARD_ITEM_FIELDS: frozenset[str] = frozenset(
    {
        "content_id",
        "file_name",
        "content_type",
        "file_kind",
        "mime",
        "created_at",
        "size_bytes",
        "preview_url",
        "download_url",
        "download_only",
        "text",
        "text_chars",
        "truncated",
        "text_status",
    }
)


# #14（2026-12-01）：text/text_chars/truncated/text_status 仅在显式
# include_text=True 时由 backend 返回。这里**永远保留在白名单里**，但投影时按
# include_text 二次过滤：即便 backend 契约被改写、默认查询也回了 text，
# 模型上下文里也不会出现正文（安全默认在 agent 侧再兜一层）。
_TEXT_ITEM_FIELDS: frozenset[str] = frozenset({"text", "text_chars", "truncated", "text_status"})


def _project_card_items(raw_items: Any, *, include_text: bool = False) -> list[dict[str, Any]]:
    """只保留卡片元数据字段，丢弃正文字段与非字典项（不编造条目）。"""
    if not isinstance(raw_items, list):
        return []
    items: list[dict[str, Any]] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        projected = {key: value for key, value in raw.items() if key in _CARD_ITEM_FIELDS}
        if not include_text:
            for key in _TEXT_ITEM_FIELDS:
                projected.pop(key, None)
        # 投影后一个有效字段都没有的条目 = 脏数据，不编造空卡片条目。
        if any(value not in (None, "") for value in projected.values()):
            items.append(projected)
    return items


def _card_result(data: Any, *, include_text: bool = False) -> dict[str, Any]:
    """backend 200 响应 → 工具返回体（三态按态说话，卡片字段白名单投影）。"""
    if not isinstance(data, dict):
        return {
            "success": False,
            "status": "unavailable",
            "items": [],
            "message": "文件服务返回了无法识别的结果，请稍后重试",
        }
    status = str(data.get("status") or "unavailable")
    items = _project_card_items(data.get("items"), include_text=include_text)
    # items 已经过 _project_card_items 过滤（空卡片不入列），bool(items) 安全。
    success = status == "ok" and bool(items)
    reason = str(data.get("reason") or "")
    if status == "ok" and not items:
        # status=ok 但命中项全被卡片白名单过滤空：不能再说"已找到文件"——
        # success=false 时 message 必须与 not_found/unavailable 同一口径，
        # 唯一一处保留的显式兜底：伪造下载链接的代价最高（点开是别人的文件或死链）。
        message = "没有找到可用的文件卡片，请如实告知用户，不要编造下载链接"
    else:
        message = {
            "ok": "已找到文件，卡片元数据如下（由客户端渲染，未读取文件正文）",
            "not_found": reason or "没有找到符合条件的文件（也可能已被删除）",
            "rejected": reason or "这份文件不属于当前用户，不能提供",
            "unavailable": reason or "文件服务暂不可用，请稍后重试",
        }.get(status, reason or "文件服务返回了未知状态")
    return {
        "success": success,
        "status": status,
        "items": items,
        "reason": reason,
        "message": message,
        "expires_in": data.get("expires_in", 900),
    }


@tool
def find_file(
    query: str = "",
    content_type: str | None = None,
    limit: int = 10,
    include_text: bool = False,
) -> str:
    """找回用户以前提交过的文件（含很久以前、已滚出对话窗口的）。
    要回答"文件里写了什么"（也就是带 `include_text=True` 调本工具）时，先
    `read_skill('find-file')`——里面有截断怎么报、正文为空或标敏感时怎么说的口径，
    这几句说错就是把没读到的内容编出来。

    什么时候用：用户说「上个月发的那个房产证 PDF 再发我一下」「把我的体检报告找出来」。
    返回的是**文件卡片元数据**（文件名/类型/时间/大小/预览URL/下载URL），
    由客户端渲染成可点开的卡片。

    正文默认不返回（安全默认）：用户只是要文件、要下载链接时，不要传 include_text。
    只有用户明确要求**总结这份文件 / 回答关于这份文件的问题**时，才传
    include_text=True：后端会带出已抽取的正文，每份最多 4000 字、一次最多 3 份，
    并给出 truncated / text_chars。truncated=true 时只能如实说"只看了前 4000 字"，
    需要更多就让用户下载原件；text_status=empty 表示这份文件没有可读正文，
    直接说"没有可读正文"；text_status=blocked_sensitive 表示
    内容被标记为敏感，正文不提供，只给卡片。

    Args:
        query: 文件名、正文或备注里的关键词（如"房产证""体检报告"）。
        content_type: 可选，按文件类型过滤（pdf/office/image/audio/video/zip/text）。
        limit: 返回条数，默认 10，最大 50；include_text=True 时后端最多回 3 份。
        include_text: 是否带出正文（默认 False）。仅用于总结/问答单份文件。

    Returns:
        JSON。status=not_found/rejected/unavailable 时按态如实转述（这几种态下没有可给的链接）。
    """
    try:
        response: BackendResponse = get_backend_client().find_file(
            q=query,
            content_type=content_type,
            limit=max(1, min(int(limit), 50)),
            include_text=bool(include_text),
        )
    except (BackendUnavailable, BackendContractError):
        return json.dumps(
            {
                "success": False,
                "status": "unavailable",
                "items": [],
                "message": "文件服务暂不可用，请稍后重试",
            },
            ensure_ascii=False,
        )
    result = _card_result(response.data, include_text=bool(include_text))
    if include_text and result.get("success"):
        # 正文相关的边界说明单独加一句，避免模型把"没正文/被截断"说成"文件很完整"。
        result["message"] = (
            "已找到文件并带出已抽取的正文（每份最多 4000 字）；"
            "truncated=true 表示只含前 4000 字，text_status=empty 表示没有可读正文，"
            "text_status=blocked_sensitive 表示敏感内容不提供正文。"
        )
        result["text_included"] = True
    return json.dumps(result, ensure_ascii=False)
