"""T2 服务间端点：文件卡片 / Markdown 导出 / C1 关联（2026-11-27）

全部挂 contents 共享 router，鉴权走 `agent_service_user`
（X-Agent-Token + X-On-Behalf-Of，fail-closed；token 未配 503 / 错 token 401），
`include_in_schema=False` —— 这些端点能以任意用户身份行事，不进公开 OpenAPI。

分工：DB 查询在本模块；字段投影 / 三态 / 输入校验在纯模块
`app.ports.file_cards`（裸单测可直接验证）。签票失败一律 unavailable，
不给空 URL、不编造；Office 无派生预览件时降级"仅下载"。

## 分层（A1 收编 · 2026-11-28）

签票 / 写对象 / 兜底删对象全部经 L2 `StoragePort`（`Depends(get_storage_port)`
注入，实现见 `app.infra.storage`）——本模块不再 import 任何 `app.services.*`。

## 审计闭合（2026-11-27）

* **C2**：不再信任 agent 送来的 Markdown 字节，backend 按当前 user 查
  `knowledge_collections` 自己拼（同 agent 侧四元素格式，不读敏感表）。
* **预览 inline / 下载 attachment**：签票传 `content_disposition`（§D1:313）。
* **审计**：导出 / 删收藏 / 关联写结构化日志（user/object_key/hash/结果/request_id），
  绝不记完整 URL、正文或明文 token；OBO 代执行审计在 deps 层。
* **exports/ 生命周期**：URL 15min 过期，但对象默认永久留存。当前仓库无对象过期
  lifecycle 配置/定时清理 job，需运维在 COS 配 `exports/{uid}/` 前缀 1 天过期规则
  （或接入 cleanup_job 定期扫描）；见文件末尾生命周期说明。
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.contents.serializers import router
from app.api.deps import agent_service_user
from app.core.config import settings
from app.core.errors import ERR_AUTH_001, ERR_CONTENT_005, ERR_CONTENT_010, ERR_FILE_001, ApiError
from app.db.models import CollectionMemoryLink, Content, KnowledgeCollection, MemoryEntry, User
from app.db.session import get_db
from app.domain.memory.undo import PERMANENT_UNDO_PAYLOAD
from app.infra.query_helpers import alive_clause
from app.infra.storage import get_storage_port
from app.ports.file_cards import (
    DOWNLOAD_TTL,
    RESULT_NOT_FOUND,
    RESULT_OK,
    RESULT_REJECTED,
    RESULT_UNAVAILABLE,
    TEXT_MAX_CHARS,
    TEXT_MODE_MAX_ITEMS,
    attachment_filename,
    build_card,
    build_collection_markdown,
    escape_like,
    export_object_key,
    is_active_memory,
    normalize_collection_payload,
    project_text,
    result,
    validate_link_input,
    validate_markdown,
)
from app.ports.file_kinds import KIND_OFFICE, KIND_PDF, KIND_VIDEO
from app.ports.preview_keys import (
    ARTIFACT_THUMB,
    is_preview_object_key,
    resolve_card_preview_key,
)
from app.ports.storage import StoragePort
from app.schemas.agent_file import (
    AgentFileResult,
    CollectionDeleteOut,
    CollectionLinkedOut,
    CollectionLinkIn,
    CollectionLinkOut,
    CollectionWriteIn,
    CollectionWriteOut,
    LinkedCollectionOut,
    LinkedMemoryOut,
    MarkdownExportIn,
    MarkdownExportOut,
    MemoryLinkedOut,
)
from app.schemas.common import ApiResponse
from app.workers.preview_job import enqueue_preview

_logger = logging.getLogger("yishu.agent_file")

# 需要异步派生预览、失败时必须"仅下载"的类型（其余走原生 presigned）
_DERIVED_KINDS = frozenset({KIND_OFFICE, KIND_VIDEO})


def _audit(action: str, user_id: str, request: Request | None, **fields) -> None:
    """结构化审计：只记元数据，不记正文、完整签名 URL 或明文 token。"""
    state = getattr(request, "state", None)
    payload = {
        "event": "AGENT_AUDIT",
        "action": action,
        "user_id": str(user_id),
        "request_id": (getattr(state, "request_id", "") if state is not None else "") or "",
        "at": datetime.now(UTC).isoformat(),
        **fields,
    }
    _logger.info("%s", payload)


def _request_id(request: Request | None) -> str:
    state = getattr(request, "state", None)
    return (getattr(state, "request_id", "") if state is not None else "") or ""


def _row_projection(row: Content) -> dict:
    """ORM → 纯 dict（卡片投影不依赖 sqlalchemy 类型）。

    D1 §314：把 extra.preview_key 归一为卡片真正可签的键——
      · PDF/图片/音频 → 原件 cos_key（原生 presigned 可看）；
      · Office/视频 → 仅当 extra 里已有派生产物键时保留，否则置 None，
        build_card 据此给 download_only=True / preview_url=None（不编造）。
    """
    projection = {
        "id": str(row.id),
        "file_name": row.file_name,
        "content_type": row.content_type,
        "file_kind": row.file_kind,
        "mime": row.mime,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "size_bytes": row.size_bytes,
        "cos_key": row.cos_key,
        "thumbnail_key": row.thumbnail_key,
        "extra": dict(row.extra or {}),
    }
    projection["extra"]["preview_key"] = resolve_card_preview_key(projection)
    return projection


def _collection_projection(row: KnowledgeCollection) -> dict:
    """收藏 ORM → 拼 Markdown 用的纯 dict（不读 memories/sensitive 表）。"""
    return {
        "content_type": row.content_type,
        "title": row.title,
        "source": row.source,
        "topics": row.topics,
        "content": row.content,
    }


def _memory_title(row: MemoryEntry) -> str:
    """关联记忆摘要标题：优先 summary，回落正文前 60 字（不回全文）。"""
    return str(row.summary or "").strip() or str(row.text or "").strip()[:60]


def _signers(
    user_id: str, storage: StoragePort
) -> tuple[Callable[[str, int], str | None], Callable[[str, int], str | None]]:
    """预览票 inline、下载票 attachment（§D1:313）。

    现签现发（不落库）；后端存储故障抛错由 build_card 转 unavailable。
    签票能力经 L2 `StoragePort` 注入（A1 收编），不再直调 `app.services.*`。
    """
    def preview(key: str, ttl: int) -> str | None:
        # §D1:313 承诺：预览票短 TTL（5 分钟）。派生产物内容寻址也不得私自延长——
        # 24h 票据把泄露窗口从 5 分钟放大到一天，是安全退化，不能用"配合缓存"覆盖承诺。
        return storage.get_download_url(
            key, user_id=user_id, ttl=ttl, content_disposition="inline"
        )

    def download(key: str, ttl: int) -> str | None:
        name = attachment_filename(key.split("/")[-1] if key else None)
        disposition = f'attachment; filename="{name}"'
        return storage.get_download_url(
            key, user_id=user_id, ttl=ttl, content_disposition=disposition
        )

    return preview, download


@router.get("/agent/file", response_model=ApiResponse[AgentFileResult], include_in_schema=False)
def agent_find_file(
    request: Request,
    q: str = Query("", max_length=200, description="按文件名/正文/备注匹配"),
    content_id: str | None = Query(None, max_length=64, description="按 id 精确取回（别人的 → rejected）"),
    content_type: str | None = Query(None, max_length=32, description="按 file_kind 或 content_type 过滤"),
    limit: int = Query(10, ge=1, le=50),
    include_text: bool = Query(
        False,
        description=(
            "是否带出已抽取的正文（默认 False，只回卡片元数据）。"
            f"True 时每份截断到 {TEXT_MAX_CHARS} 字、一次最多 {TEXT_MODE_MAX_ITEMS} 份；"
            "仅供用户明确要求总结/问答时使用"
        ),
    ),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
    storage: StoragePort = Depends(get_storage_port),
):
    """找回原件：默认只回卡片元数据，不把文件正文/字节读进模型上下文。

    #14（2026-12-01）：用户明确要求"帮我总结这份文件/回答关于这份文件的问题"时，
    调用方显式传 include_text=True —— 后端返回已抽取正文的**截断投影**
    （≤4000 字/份、≤3 份/次），并带 truncated/text_chars 让模型如实说明看到了多少；
    没正文回 text_status=empty，绝不用空字符串冒充成功。默认行为完全不变。
    """
    if include_text:
        # 总量上限：3 份 × 4000 字。超出部分必须逐份再取，不能一次灌进上下文。
        limit = min(limit, TEXT_MODE_MAX_ITEMS)
    sign_preview, sign_download = _signers(str(user.id), storage)
    if content_id:
        try:
            uuid.UUID(content_id)
        except (ValueError, TypeError):
            return ApiResponse(data=result(RESULT_NOT_FOUND, reason="文件不存在").as_dict())
        target = db.get(Content, content_id)
        if target is None or target.deleted_at is not None:
            return ApiResponse(data=result(RESULT_NOT_FOUND, reason="文件不存在或已删除").as_dict())
        if str(target.user_id) != str(user.id):
            return ApiResponse(data=result(RESULT_REJECTED, reason="文件不属于当前用户").as_dict())
        rows = [target]
    else:
        stmt = select(Content).where(
            Content.user_id == str(user.id), alive_clause(Content)
        )
        if content_type:
            stmt = stmt.where(
                or_(Content.file_kind == content_type, Content.content_type == content_type)
            )
        if q:
            # %/_ 是 LIKE 通配符：转义后加 escape='\\'，让搜索词按字面量匹配。
            pattern = f"%{escape_like(q)}%"
            stmt = stmt.where(
                or_(
                    Content.file_name.ilike(pattern, escape="\\"),
                    Content.text.ilike(pattern, escape="\\"),
                    Content.remark.ilike(pattern, escape="\\"),
                )
            )
        rows = list(
            db.execute(stmt.order_by(Content.created_at.desc()).limit(limit)).scalars().all()
        )

    if not rows:
        return ApiResponse(data=result(RESULT_NOT_FOUND, reason="没有匹配的文件").as_dict())

    cards = []
    skipped = 0
    text_chars_sent = 0
    for row in rows:
        projection = _row_projection(row)
        card, ok = build_card(projection, sign_preview=sign_preview, sign_download=sign_download)
        if not ok:
            # 逐卡降级（可选差距 10）：一张签票失败不再拖垮整批，跳过该卡继续。
            skipped += 1
            continue
        kind = str(row.file_kind or row.content_type or "").lower()
        preview_key = projection["extra"].get("preview_key")
        if kind in _DERIVED_KINDS and not is_preview_object_key(preview_key):
            # Office/视频派生失败或尚未产出：video 的 build_card 会回退签原件，
            # 这里强制收回到"仅下载"，绝不把原件当假预览下发。
            card["preview_url"] = None
            card["download_only"] = True
        if include_text:
            # 敏感内容只打标签、正文不清空（file_handlers.py:58）；服务间代读不是
            # 用户本人解锁保险箱，故正文一律不外发，只回明确状态。
            if (row.sensitive_status or "正常") != "正常":
                card.update(
                    {
                        "text": None,
                        "text_chars": 0,
                        "truncated": False,
                        "text_status": "blocked_sensitive",
                    }
                )
            else:
                text_projection = project_text(row.text, max_chars=TEXT_MAX_CHARS)
                card.update(text_projection)
                text_chars_sent += int(text_projection["text_chars"] or 0)
        cards.append(card)

    # D1 §314 懒预转：首次读到尚无派生件的 Office/视频时投低优 job。
    # enqueue_preview 内部吞掉 Redis/RQ 故障，不影响本次卡片响应。
    if getattr(settings, "preview_enabled", True):
        for row in rows:
            kind = str(row.file_kind or row.content_type or "").lower()
            extra = row.extra or {}
            needs_derive = (
                kind in _DERIVED_KINDS
                and not is_preview_object_key(extra.get("preview_key"))
            ) or (
                kind == KIND_PDF
                and ARTIFACT_THUMB not in (extra.get("preview_artifacts") or {})
            )
            if needs_derive:
                enqueue_preview(str(row.id))

    if not cards:
        return ApiResponse(
            data=result(RESULT_UNAVAILABLE, reason="文件存储暂不可用，请稍后再试").as_dict()
        )
    if include_text:
        # 只记"带出了多少字"，绝不记正文本身（txt 可能含证件号/病历）。
        _audit(
            "find_file_text", str(user.id), request, cards=len(cards),
            text_chars=text_chars_sent, result="success",
            request_id=_request_id(request),
        )
    reason = f"{skipped} 张卡片的存储签名暂不可用，已跳过" if skipped else ""
    return ApiResponse(data=result(RESULT_OK, reason=reason, items=cards).as_dict())


@router.post("/agent/export", response_model=ApiResponse[MarkdownExportOut], include_in_schema=False)
def agent_export_markdown(
    request: Request,
    req: MarkdownExportIn,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
    storage: StoragePort = Depends(get_storage_port),
):
    """C2：backend 按当前 user 查收藏 → 拼 Markdown → 对象存储 → 15min 附件票。

    绝不收 agent 送来的 Markdown/`title` 字节（schema extra=forbid）：被污染的 agent
    无法把全量敏感记忆拼进来让后端签名下发。空收藏 422 不给链接。
    """
    # 后端权威查询：只查当前 user 的收藏；collection_ids 只是缩小范围的选择器。
    stmt = select(KnowledgeCollection).where(KnowledgeCollection.user_id == str(user.id))
    if req.collection_ids:
        selected: list[int] = []
        for raw in req.collection_ids:
            try:
                cid = int(str(raw).strip())
            except (TypeError, ValueError):
                raise ApiError(ERR_CONTENT_005, "collection_ids 必须为整数字符串", http=422) from None
            if cid > 0:
                selected.append(cid)
        if not selected:
            raise ApiError(ERR_CONTENT_005, "collection_ids 无有效项", http=422)
        stmt = stmt.where(KnowledgeCollection.id.in_(selected))
    rows = list(db.execute(stmt.order_by(KnowledgeCollection.created_at.desc())).scalars().all())
    # 纵深防御：即便上游 SQL 条件被改写，也绝不把别人的收藏拼进来。
    owned = [r for r in rows if str(r.user_id) == str(user.id)]

    try:
        markdown = validate_markdown(build_collection_markdown([_collection_projection(r) for r in owned]))
    except ValueError as exc:
        raise ApiError(
            ERR_CONTENT_005, str(exc), http=422, details={"status": "empty"}
        ) from exc

    key = export_object_key(str(user.id), "收藏")
    digest = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    try:
        storage.put_object(key, markdown.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001 —— 存储写失败统一 ERR_FILE_001 503，不冒 500
        _audit(
            "export_markdown", str(user.id), request, object_key=key,
            markdown_bytes=len(markdown.encode("utf-8")), markdown_sha256=digest[:16],
            result="failure", stage="put_object", request_id=_request_id(request),
        )
        raise ApiError(ERR_FILE_001, "导出写入失败，请稍后重试", http=503) from exc

    try:
        url = storage.get_download_url(
            key,
            user_id=str(user.id),
            ttl=DOWNLOAD_TTL,
            content_disposition='attachment; filename="collection.md"',
        )
    except Exception as exc:  # noqa: BLE001
        storage.best_effort_delete(key)
        _audit(
            "export_markdown", str(user.id), request, object_key=key,
            markdown_bytes=len(markdown.encode("utf-8")), markdown_sha256=digest[:16],
            result="failure", stage="sign", request_id=_request_id(request),
        )
        raise ApiError(ERR_FILE_001, "导出签名失败，请稍后重试", http=503) from exc
    if not url:
        storage.best_effort_delete(key)
        _audit(
            "export_markdown", str(user.id), request, object_key=key,
            markdown_bytes=len(markdown.encode("utf-8")), markdown_sha256=digest[:16],
            result="failure", stage="sign_empty_url", request_id=_request_id(request),
        )
        raise ApiError(ERR_FILE_001, "导出签名失败，请稍后重试", http=503)

    # 成功留痕：不记完整 URL、不记正文，只记对象键/长度/hash/结果。
    _audit(
        "export_markdown", str(user.id), request, object_key=key,
        markdown_bytes=len(markdown.encode("utf-8")), markdown_sha256=digest[:16],
        result="success", scope=req.scope, request_id=_request_id(request),
    )
    return ApiResponse(
        data=MarkdownExportOut(
            url=url, expires_in=DOWNLOAD_TTL, object_key=key, total_collections=len(owned)
        )
    )


@router.get(
    "/agent/collection/{collection_id}/linked",
    response_model=ApiResponse[CollectionLinkedOut],
    include_in_schema=False,
)
def agent_collection_linked(
    request: Request,
    collection_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """C1 正向：按收藏查关联记忆（真实读取 secondary 关系，不止声明）。"""
    collection = db.get(KnowledgeCollection, collection_id)
    if collection is None:
        raise ApiError(ERR_CONTENT_010, "收藏不存在", http=404)
    if str(collection.user_id) != str(user.id):
        raise ApiError(ERR_AUTH_001, "收藏不属于当前用户", http=403)

    rows = db.execute(
        select(MemoryEntry)
        .join(CollectionMemoryLink, CollectionMemoryLink.memory_id == MemoryEntry.entry_id)
        .where(CollectionMemoryLink.collection_id == collection_id)
    ).scalars().all()
    items = [
        LinkedMemoryOut(memory_id=str(r.entry_id), title=_memory_title(r))
        for r in rows
        if str(r.user_id) == str(user.id)  # 纵深防御：只带出本人的记忆
    ]
    return ApiResponse(data=CollectionLinkedOut(collection_id=collection_id, linked_memories=items))


@router.get(
    "/agent/memory/{memory_id}/linked",
    response_model=ApiResponse[MemoryLinkedOut],
    include_in_schema=False,
)
def agent_memory_linked(
    request: Request,
    memory_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """C1 反向：按记忆查关联收藏（与正向共用同一关联表，做实双向带出）。"""
    memory = db.scalar(select(MemoryEntry).where(MemoryEntry.entry_id == memory_id))
    if memory is None:
        raise ApiError(ERR_CONTENT_010, "记忆不存在", http=404)
    if str(memory.user_id) != str(user.id):
        raise ApiError(ERR_AUTH_001, "记忆不属于当前用户", http=403)

    rows = db.execute(
        select(KnowledgeCollection)
        .join(
            CollectionMemoryLink,
            CollectionMemoryLink.collection_id == KnowledgeCollection.id,
        )
        .where(CollectionMemoryLink.memory_id == memory_id)
    ).scalars().all()
    items = [
        LinkedCollectionOut(
            collection_id=int(r.id), title=r.title, content_type=r.content_type
        )
        for r in rows
        if str(r.user_id) == str(user.id)
    ]
    return ApiResponse(data=MemoryLinkedOut(memory_id=memory_id, linked_collections=items))


@router.post(
    "/agent/collection-link",
    response_model=ApiResponse[CollectionLinkOut],
    include_in_schema=False,
)
def agent_link_collection_memory(
    request: Request,
    req: CollectionLinkIn,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """C1：收藏↔记忆关联；复合主键幂等，只写关联表，不改 related_memory_ids。"""
    try:
        collection_id, memory_id = validate_link_input(req.collection_id, req.memory_id)
    except ValueError as exc:
        raise ApiError(ERR_CONTENT_005, str(exc), http=422) from exc

    collection = db.get(KnowledgeCollection, collection_id)
    if collection is None:
        raise ApiError(ERR_CONTENT_010, "收藏不存在", http=404)
    if str(collection.user_id) != str(user.id):
        raise ApiError(ERR_AUTH_001, "收藏不属于当前用户", http=403)

    memory = db.scalar(
        select(MemoryEntry).where(MemoryEntry.entry_id == memory_id)
    )
    if memory is None:
        raise ApiError(ERR_CONTENT_010, "记忆不存在", http=404)
    if str(memory.user_id) != str(user.id):
        raise ApiError(ERR_AUTH_001, "记忆不属于当前用户", http=403)
    if not is_active_memory(
        {"valid_to": memory.valid_to, "superseded_by": memory.superseded_by}
    ):
        raise ApiError(ERR_CONTENT_005, "记忆已失效或已被替代，不能关联", http=422)

    if db.get(CollectionMemoryLink, (collection_id, memory_id)) is None:
        try:
            db.add(CollectionMemoryLink(collection_id=collection_id, memory_id=memory_id))
            db.commit()
        except IntegrityError:
            # 并发下另一请求抢先插入：先查后插的 TOCTOU 命中复合主键唯一约束。
            # 语义上"已关联"就是幂等成功，rollback 后按成功回执，绝不 500。
            db.rollback()
    _audit(
        "collection_link", str(user.id), request, collection_id=collection_id,
        memory_id=memory_id, result="success", request_id=_request_id(request),
    )
    return ApiResponse(
        data=CollectionLinkOut(linked=True, collection_id=collection_id, memory_id=memory_id)
    )


@router.post(
    "/agent/collection", response_model=ApiResponse[CollectionWriteOut], include_in_schema=False
)
def agent_create_collection(
    request: Request,
    req: CollectionWriteIn,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """B2 收藏写迁 HTTP：授权闸在 backend，user_id 只从服务间身份取。"""
    try:
        payload = normalize_collection_payload(req.model_dump())
    except ValueError as exc:
        raise ApiError(ERR_CONTENT_005, str(exc), http=422) from exc
    row = KnowledgeCollection(
        user_id=str(user.id),
        **payload,
        importance=3,
        created_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    _audit(
        "collection_create", str(user.id), request, collection_id=int(row.id),
        result="success", request_id=_request_id(request),
    )
    return ApiResponse(data=CollectionWriteOut(collection_id=int(row.id), saved=True))


@router.delete(
    "/agent/collection/{collection_id}",
    response_model=ApiResponse[CollectionDeleteOut],
    include_in_schema=False,
)
def agent_delete_collection(
    request: Request,
    collection_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """B5 永久删收藏：只删本人；关联行由 FK ON DELETE CASCADE 清理。

    OBO 代理下的高敏操作（删收藏）留结构化审计，便于追溯谁在何时代理了谁。
    """
    row = db.get(KnowledgeCollection, collection_id)
    if row is None:
        return ApiResponse(data=CollectionDeleteOut(collection_id=collection_id, deleted=False))
    if str(row.user_id) != str(user.id):
        _audit(
            "collection_delete", str(user.id), request, collection_id=collection_id,
            result="forbidden", request_id=_request_id(request),
        )
        raise ApiError(ERR_AUTH_001, "收藏不属于当前用户", http=403)
    db.delete(row)
    db.commit()
    _audit(
        "collection_delete", str(user.id), request, collection_id=collection_id,
        result="success", request_id=_request_id(request),
    )
    # 硬删：不可找回。字段照样给，和记忆删除保持同一形状（D-018）
    return ApiResponse(data=CollectionDeleteOut(
        collection_id=collection_id, deleted=True,
        undoable=PERMANENT_UNDO_PAYLOAD["undoable"],
        restore_days=PERMANENT_UNDO_PAYLOAD["restore_days"],
    ))


# ── exports/ 生命周期（差距 5）────────────────────────────────────────────
# 导出对象写在 `exports/{uid}/{uuid}-{safe}.md`，签名 URL 15min 失效，但对象本身
# 目前**永久留存**（fake/fs 落在内存/磁盘，COS 落在桶里）。仓库现有 cleanup_job
# 只扫描 `uploads/` 孤儿分片，没有对象过期 lifecycle 配置。
# 运维需二选一（本代码不做自动删除，避免 15min 窗口内提前失效）：
#   ① COS 控制台配 `exports/` 前缀 1 天过期生命周期规则（推荐，零代码）；
#   ② cron 每日扫描对象键前缀 `exports/`、mtime > 1 天的对象批量删除。
# 期间日志审计（本模块 _audit）保留 object_key 供核对，不记正文/完整 URL。
