"""数据导出路由（US-42 · 卡E03 W3 恢复；原实现见 stash 49bed24 考古）

GET /api/v1/export —— 全量导出（默认 JSON 元数据+URL；format=zip 时语音/文本/元数据进包，照片给签名链接）
  - 登录鉴权（get_current_user）+ 用户隔离（services 层全部按 user_id 过滤）
  - 分页防护：services/export.py 内按 id 键集分块取数 + 每类上限截断（truncated）
  - 限流防护：进程内滑动窗口（每小时每用户上限，防重操作被刷）
  - 响应：application/json + Content-Disposition attachment（下载文件）

与旧实现差异（2026-09-04 卡E03 恢复时）：
  - format 参数校验改走 FastAPI Query pattern（非法 → 422 VALIDATION_ERROR 信封）；
    旧 ERR_EXPORT_001 不在现行错误登记表（core/errors.py 唯一真源），不新增裸码
  - main.py 已注册本 router（旧版由集成 Agent 接线，本次卡E03 域内自行加注册行）
  - 生产多副本限流如需 Redis 全局语义，把 /api/v1/export 登记进
    core/ratelimit.py 的 _DOMAIN_SCOPES（该文件不在卡E03 域，留主控拍板）
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api import make_router
from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db

# 每类导出上限只从 infra 侧取——唯一定义在 app/infra/export.py:EXPORT_MAX_PER_TYPE，
# api 层不另抄一份 2000，免得两处漂移。调大它会按条数线性抬高单次响应的内存占用
# （payload 全在内存里拼完才序列化），改之前必须先估内存，不能只改数字。
from app.infra.export import (
    EXPORT_MAX_PER_TYPE,
    build_export_zip,
    get_export_port,
)
from app.ports.ports_extra import ExportPort

router = make_router(prefix="/api/v1", tags=["export"])

# ---- 导出限流（进程内滑动窗口；单副本 MVP 语义）----
EXPORT_WINDOW_SECONDS = 3600          # 窗口：1 小时
EXPORT_MAX_PER_WINDOW = 5             # 每用户每小时最多 5 次全量导出

_EXPORT_BUCKETS: dict[str, deque] = defaultdict(deque)
_EXPORT_LOCK = threading.Lock()


def _export_allowed(user_id: str) -> bool:
    """进程内滑动窗口放行判定（线程安全；超窗清旧计数）"""
    now = time.monotonic()
    with _EXPORT_LOCK:
        bucket = _EXPORT_BUCKETS[user_id]
        while bucket and now - bucket[0] >= EXPORT_WINDOW_SECONDS:
            bucket.popleft()
        bucket.append(now)
        return len(bucket) <= EXPORT_MAX_PER_WINDOW


def _json_default(obj):
    """datetime/date/UUID → 可 JSON 序列化（ISO8601；UTC 统一 Z 后缀，对齐客户端契约）"""
    if isinstance(obj, (datetime, date)):
        s = obj.isoformat()
        if isinstance(obj, datetime) and obj.tzinfo is not None and s.endswith("+00:00"):
            s = s[:-6] + "Z"
        return s
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"导出负载含不可序列化类型: {type(obj)}")


@router.get("/export")
def export_user_data(
    format: str = Query("json", pattern="^(json|zip)$", description="导出格式：json 元数据 / zip 归档"),
    cursor: str | None = Query(None, max_length=2048, description="上一页返回的 next_cursor"),
    db: Session = Depends(get_db),
    port: ExportPort = Depends(get_export_port),
    user: User = Depends(get_current_user),
):
    """全量数据导出（US-42）：contents + events + profile + corrections 元数据，
    不含图片二进制（url 为存储引用）。响应为 JSON 文件（Content-Disposition）。

    安全：需登录（get_current_user）；数据按当前用户隔离（services 层按 user_id
    过滤）；分块取数 + 每类上限截断（truncated）+ 每用户限流（超限 429）。同步返回。

    为什么保持同步 `def` 而不是改 `async def` + run_in_threadpool（#38 复核结论）：
    FastAPI 本来就把同步路由丢进线程池跑，事件循环不会被这段读库/打包阻塞；
    改成 async def 后只有 run_in_threadpool 包住的那一小段下线，其余逻辑（限流、
    审计提交、响应组装）反而回到事件循环上，纯负收益。故不改，只补截断指引。
    """
    if not _export_allowed(str(user.id)):
        return Response(
            status_code=429,
            content=json.dumps(
                {
                    "code": "RATE_LIMITED",
                    "message": "导出请求过于频繁，请稍后再试",
                    "request_id": "",
                },
                ensure_ascii=False,
            ),
            media_type="application/json",
            headers={"Retry-After": str(EXPORT_WINDOW_SECONDS)},
        )

    try:
        export_payload = port.payload(
            str(user.id), cursor=cursor or "", include_media_links=(format == "zip")
        )
        payload = export_payload.as_dict()
    except ValueError:
        return Response(
            status_code=422,
            content=json.dumps(
                {"code": "VALIDATION_ERROR", "message": "无效的分页游标", "request_id": "",
                 "details": {"errors": [{"loc": ["query", "cursor"], "msg": "invalid cursor"}]}},
                ensure_ascii=False,
            ),
            media_type="application/json",
        )

    # B6 审计：只在真实导出成功后留痕；必须显式 commit——get_db 依赖不会自动提交，
    # 只 flush 的审计行会随会话关闭回滚（四路审判 P0-1：导出审计从未落库）。
    from app.infra.audit import record_audit
    record_audit(db, str(user.id), action="export_requested", target=format)
    try:
        db.commit()
    except Exception:  # noqa: BLE001 —— 审计写失败不得让已生成的导出失败
        db.rollback()

    stamp = time.strftime("%Y%m%d")

    # 截断指引（#38）：truncated 原来只有一个布尔值，用户拿到文件既不知道"是被砍了"，
    # 也不知道下一步做什么。这里只**追加**一个说明键 truncated_hint，不动任何既有字段名
    # 与六段结构；导入侧 validate_import_payload 只校验六段存在与类型，未知键被忽略，
    # 所以对旧版本导入无影响。指引写"带 next_cursor 续拉"而不是"按时间分段"——本接口
    # 没有时间区间参数，唯一的多页手段就是响应里已有的 next_cursor。
    if payload.get("truncated"):
        payload["truncated_hint"] = (
            f"单次导出每类（内容/事件/纠错/记忆/人物）最多 {EXPORT_MAX_PER_TYPE} 条，"
            "超出部分已截断（truncated=true）。把本次的 next_cursor 原样带到下一次请求："
            "GET /api/v1/export?cursor=<next_cursor>，直到 truncated=false 即已拉全。"
        )

    if format == "zip":
        archive, zip_truncated = build_export_zip(payload)
        if zip_truncated:
            payload["truncated"] = True
        return Response(
            content=archive,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="yishu-export-{stamp}.zip"'},
        )

    filename = f"yishu-export-{stamp}.json"
    return Response(
        content=json.dumps(payload, ensure_ascii=False, default=_json_default),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── 数据导入（功能清单第 16 项 · 2026-11-25 用户拍板：导入也做）────────
# 设计口径：`services/import_data.py` 模块 docstring。要点：
#   只认本系统 schema_version=1.0 导出文件；user_id 一律取当前登录用户；
#   按 id 幂等；整批事务；敏感项重加密，不信任外部密文。


@router.post("/import")
def import_user_data(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导入本系统导出的 JSON 数据（用户备份/迁移）。

    - 幂等：已存在的 id 跳过，重复导入不产生副本
    - 归属强制：所有行归当前登录用户，payload 里的 user_id_hashed 不改归属
    - 敏感项重加密：导出里的明文 topic 经 encrypt_topic 重新生成密文+盲索引
    - 整批事务：任一段失败全部回滚
    """
    import logging

    from app.core.errors import ApiError
    from app.ports.ports_extra import validate_import_payload

    logger = logging.getLogger(__name__)

    ok, reason = validate_import_payload(payload)
    if not ok:
        raise ApiError("IMPORT_001", f"导入文件不合规格：{reason}", http=400)

    try:
        counts = get_export_port(db).import_payload(str(user.id), payload)
    except ValueError as exc:
        raise ApiError("IMPORT_001", str(exc), http=400) from exc
    except Exception as exc:  # noqa: BLE001 —— 数据库异常归一，不泄漏内部细节
        logger.warning("导入失败 user=%s kind=%s", user.id, type(exc).__name__, exc_info=True)
        raise ApiError("IMPORT_002", "导入失败，数据已回滚，未产生部分导入", http=500) from exc

    return {
        "imported": counts,
        "user_id": str(user.id),
        "note": "已存在的记录按 id 跳过；敏感话题已重新加密。",
    }
