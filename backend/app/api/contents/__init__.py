"""内容路由：四类素材上传主链路（API-002）+ 相册直传（COS STS，决策 #10）

真实 DB 接入（S1-02）：
- contents 表入库 + perceptual_hash 去重（Q16，同用户唯一）
- RQ 入队异步 AI 管线（API-016：收件→转写→分类→聚类；API 立即返回）
- 分页游标（API-006）

客户端第一波（2026-08-24，B-BE-1/2）：
- POST /api/v1/contents/upload：照片 multipart 中转上传（客户端→后端→storage→contents→管线）
- 复用 create_content 的去重（409）/护栏（moderate）/类型白名单语义

拆包（重构波 B2，2026-09-24）：原单文件 902 行拆为子包，本模块保留核心 6 端点
（upload / create / list / detail / remark 更新 / delete）。⚠️ `MAX_PHOTO_BYTES` 与
`enqueue_unique` 必须仍是**本模块**级属性（测试 monkeypatch 打在 app.api.contents.*）；
其余端点见 serializers / profile_sensitive / favorites / trash / waveform 子模块，
`router` / `profile_sensitive_router` / `favorites_router` / `trash_router` 在文件末尾再导出。
"""
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.contents.serializers import _attach_thumb, _to_out, router
from app.api.deps import (
    PageParams,
    find_alive_content_by_cgid,
    get_current_user,
    load_alive_content,
    pagination_params,
    uuid4_str,
)
from app.core.errors import (
    ERR_CONTENT_001,
    ERR_CONTENT_002,
    ERR_CONTENT_003,
    ERR_CONTENT_005,
    ERR_CONTENT_006,
    ERR_CONTENT_007,
    ERR_CONTENT_008,
    ERR_CONTENT_009,
    ERR_CONTENT_010,
    ApiError,
)
from app.core.queue import (
    DEFAULT_JOB_TIMEOUT,
    QUEUE_LOW,
    enqueue_unique,
)
from app.db.models import Content, User
from app.db.session import get_db
from app.infra.memory import get_memory_port
from app.ports.memory import MemoryPort
from app.schemas.common import ApiResponse, Page
from app.schemas.content import (
    TRASH_RETENTION_DAYS,
    BatchImportItemResult,
    BatchImportRequest,
    BatchImportResult,
    ContentCreate,
    ContentDeleteOut,
    ContentOut,
    ContentRemarkUpdate,
)
from app.services import sync_writes
from app.services.errors import NotFoundError
from app.services.external.storage import get_storage_backend
from app.services.file_magic import is_photo_bytes
from app.services.photo_content import (
    DuplicateError,
    ModerateRejectError,
    reflow_violation,
)
from app.services.photo_content import (
    register_photo_content as photo_register,
)
from app.services.photo_exif import extract_exif_datetime, extract_exif_gps
from app.services.pipeline import process_content
from app.services.storage_keys import user_scoped_prefixes
from app.services.sync_common import parse_ts
from app.services.upload_meta import (
    ALLOWED_PHOTO_EXTS,
    MAX_PHOTO_BYTES,
    MetaValidationError,
    parse_photo_meta,
)

logger = logging.getLogger("yishu.contents")

# 照片上传共享常量（TD-P2B · S1-H2 收口：MAX_PHOTO_BYTES/ALLOWED_PHOTO_EXTS 收敛到
# services/upload_meta.py，与分片链路 register_photo_content 同源；此处保留模块级名字
# 供 upload_photo 引用与测试 monkeypatch（test_content_upload 缩小上限用））
# ⚠️ 2026-10-14：`_MAX_IMAGE_PIXELS` 与两个 EXIF 助手（拍摄时间 / GPS）已**下沉**到
# `app/services/photo_exif.py` —— 本文件在新增 EXIF GPS 兜底后达 642 行、越过结构
# 棘轮阈值 600（被结构轴拦截）。拆分不只是为过门禁：EXIF 解析与 HTTP 无关、依赖 PIL
# 重库，本就属 services 层；分片上传路径将来也可直接复用。
# 注意 `MAX_PHOTO_BYTES` 相关的 monkeypatch 锚点**仍留在本模块**（测试依赖，勿一并搬走）。


def _validate_cos_key(db: Session, user_id: str, cos_key: str) -> None:
    """TD-P3 M4（审查中危）：create_content 自供 cos_key 归属/前缀/存在性校验

    仅允许本用户前缀（`storage_keys.user_scoped_prefixes(uid)`，含 wechat/）
    且对象已存在（或已登记为本用户同 cos_key 内容——幂等回退），否则 422 CONTENT_009。
    防跨租户对象拉进自己管线（M4：已知他人 key 可被处理留存）与任意 key 触发存储遍历。

    D02-2/D09-2（2026-09-25）：前缀集合取自 `services/storage_keys.py` 单一来源；
    补 `wechat/{uid}/` 以消除「微信原件不可入库」的潜伏 422（此前 4 处字面量各自维护）。
    """
    allowed = user_scoped_prefixes(user_id)
    if not cos_key.startswith(allowed):
        raise ApiError(ERR_CONTENT_009, "cos_key 非法或不属于当前用户", http=422)
    from app.services.external.storage import get_storage_backend

    if get_storage_backend().object_exists(cos_key):
        return
    # 幂等回退：对象可能已被搬移/清理，但同用户已登记同 cos_key 内容（旧客户端重复建）
    existing = db.scalar(
        select(Content).where(
            Content.user_id == user_id,
            Content.cos_key == cos_key,
            Content.deleted_at.is_(None),
        )
    )
    if existing is not None:
        return
    raise ApiError(ERR_CONTENT_009, "cos_key 指向的对象不存在", http=422)


def _resolve_size_bytes(req: ContentCreate) -> int | None:
    """A9（2026-09-09 缺口收口）：确定入库的原件字节数

    优先级：客户端显式声明（ContentCreate.size_bytes，可选字段）>
    带 cos_key 时从存储实测（voice 单段链路字节已在存储里）> None。
    实测失败（KeyError/存储故障等）降级 None——不阻塞建记录，
    与分片 complete 主链（services/upload/register.py size_bytes=len(data)）对齐口径。
    """
    if req.size_bytes is not None:
        return req.size_bytes
    if not req.cos_key:
        return None
    try:
        return len(get_storage_backend().get_object(req.cos_key))
    except Exception:  # noqa: BLE001 —— 降级不阻塞建记录（object_exists 已过存在性校验，此处防并发删对象/存储抖动）
        logger.warning("size_bytes 存储实测失败（降级 None 不阻塞入库）key=%s", req.cos_key)
        return None


@router.post("/upload", response_model=ApiResponse[ContentOut])
def upload_photo(
    file: UploadFile = File(...),
    meta: str = Form("{}"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """照片中转上传（客户端第一波 B3/B4：multipart → storage → contents → 管线）

    multipart 表单：
      file: 照片文件（jpg/jpeg/png/webp/heic/heif，≤20MB）
      meta: JSON 字符串 {taken_at, gps_lat, gps_lng, perceptual_hash, source, extra}

    语义与 create_content 对齐：perceptual_hash 409 去重 / moderate 护栏 /
    source 白名单；照片原件落 storage（cos_key），随后入队 process_content。
    F1/P0-6 双轨收口：去重/护栏/建记录/入队统一委托 services/photo_content.py
    （dedup_key="perceptual_hash" + moderate=True），本函数只做协议适配。
    """
    # 1+3. meta 解析与字段校验（TD-P2B · S1-H2 收口：与分片链路 register_photo_content
    #      同一契约——taken_at ISO/gps 边界/source 白名单统一走 upload_meta.parse_photo_meta；
    #      字段契约错误优先返回 CONTENT_005）
    try:
        photo_meta = parse_photo_meta(meta)
    except MetaValidationError as exc:
        raise ApiError(ERR_CONTENT_005, str(exc), http=422) from exc
    meta_obj = photo_meta.raw

    # 2. 文件校验（类型白名单 + 非空 + 大小上限 + 魔数嗅探）
    ext = Path(file.filename or "").suffix.lower()
    content_type = (file.content_type or "").lower()
    if ext not in ALLOWED_PHOTO_EXTS and not content_type.startswith("image/"):
        raise ApiError(ERR_CONTENT_006, "仅支持照片文件（jpg/png/webp/heic）", http=422)
    data = file.file.read()
    if not data:
        raise ApiError(ERR_CONTENT_006, "文件为空", http=422)
    if len(data) > MAX_PHOTO_BYTES:
        raise ApiError(
            ERR_CONTENT_007,
            f"照片超过大小上限（{MAX_PHOTO_BYTES // 1024 // 1024}MB）",
            http=413,
        )
    # P0-3（审查 H3）：魔数校验——扩展名/content_type 头均不可信，
    # `.jpg` 文件名 + 任意字节（HTML/脚本）必须拒（防内容投毒）
    if not is_photo_bytes(data):
        raise ApiError(
            ERR_CONTENT_006, "文件内容与照片格式不符（魔数校验失败）", http=422
        )

    perceptual_hash = meta_obj.get("perceptual_hash") or None
    extra = meta_obj.get("extra") if isinstance(meta_obj.get("extra"), dict) else None

    # 3+4+5. 照片注册唯一编排（F1/P0-6 双轨收口）：去重（perceptual_hash 409）→
    #       moderate 护栏 → 原件落 storage → 建记录 → enqueue_unique 入队，
    #       统一委托 services/photo_content.py（参数化 dedup_key/moderate/mode）。
    #       EXIF 拍摄时间优先（相机真值；客户端时间可能被扫描污染）。
    exif_taken = extract_exif_datetime(data)
    # 2026-10-14（台账 §4.20 / 审计 §2）：客户端**没带** GPS 时，用照片自身的 EXIF GPS 兜底。
    # 此前这条路径从不带地点（客户端把经纬度硬编码为 null，后端也不看 EXIF）——这是
    # 「拍照上传的定位功能没有起效」的直接成因。EXIF 为 WGS84；转 GCJ-02 统一在
    # `amap.get_place` 入口做（单一转换点）。
    # EXIF GPS 是照片本身的事实，优先于客户端“打开记录面板时”的位置；
    # 照片没有有效 GPS 时才保留客户端值，作为相机新拍兜底。
    exif_gps = extract_exif_gps(data)
    if exif_gps is not None:
        photo_meta.gps_lat, photo_meta.gps_lng = exif_gps
    ext_safe = ext if ext in ALLOWED_PHOTO_EXTS else ".jpg"
    try:
        content_id = photo_register(
            db,
            user.id,
            dedup_key="perceptual_hash",
            moderate=True,
            mode="original",
            meta_obj=photo_meta.raw,
            photo_meta=photo_meta,
            perceptual_hash=perceptual_hash,
            data=data,
            ext=ext_safe,
            exif_taken_at=exif_taken,
            extra=extra,
            enqueue_thumbnail=False,
        )
    except DuplicateError as exc:
        raise ApiError(ERR_CONTENT_002, exc.message, http=409) from exc
    except ModerateRejectError as exc:
        raise ApiError(ERR_CONTENT_003, exc.message, http=422) from exc
    record = db.get(Content, content_id)
    return ApiResponse(data=_to_out(record))


@router.post("/batch", response_model=ApiResponse[BatchImportResult])
def batch_import_contents(
    req: BatchImportRequest,
    db: Session = Depends(get_db),
    memory: MemoryPort = Depends(get_memory_port),
    user: User = Depends(get_current_user),
):
    """历史批量入库（功能清单第 11 项 · 非备份恢复导入）。

    与 POST /import（第 16 项六段 JSON 备份恢复）是两回事：本端点收内容元数据
    列表，逐条复用 create_content 的幂等/护栏/去重/入队逻辑（不造第二套），
    全批落库后跑一次 L0–L3 full 聚合。

    - 单条失败（重复/敏感/非法）只记入结果，不中断整批
    - client_generated_id 幂等：已存在的条目计 skipped，不重复入库
    - run_aggregation=false 便于分批导入后手动触发一次聚合
    """
    items: list[BatchImportItemResult] = []
    created = skipped = failed = 0

    for index, item in enumerate(req.items):
        try:
            existing = None
            if item.client_generated_id:
                existing = find_alive_content_by_cgid(db, user.id, item.client_generated_id)
            response = create_content(item, db, memory, user)
            data = response.data or {}
            content_id = str(data.get("id") or "")
            if existing is not None and content_id == str(existing.id):
                skipped += 1
            else:
                created += 1
            items.append(BatchImportItemResult(
                index=index,
                client_generated_id=item.client_generated_id,
                ok=True,
                content_id=content_id,
            ))
        except ApiError as exc:
            failed += 1
            items.append(BatchImportItemResult(
                index=index,
                client_generated_id=item.client_generated_id,
                ok=False,
                error=exc.message,
            ))

    aggregation = None
    if req.run_aggregation and created > 0:
        try:
            from app.services.events.aggregate import aggregate_user

            aggregation = aggregate_user(db, str(user.id), mode="full")
        except Exception as exc:  # noqa: BLE001 —— 聚合失败不否定已入库内容
            logger.warning("batch aggregation failed user=%s: %s", user.id, exc, exc_info=True)
            aggregation = {"status": "failed", "error": type(exc).__name__}

    return ApiResponse(data=BatchImportResult(
        total=len(req.items),
        created=created,
        skipped=skipped,
        failed=failed,
        items=items,
        aggregation=aggregation,
    ))


@router.post("", response_model=ApiResponse[ContentOut])
def create_content(
    req: ContentCreate,
    db: Session = Depends(get_db),
    memory: MemoryPort | None = Depends(get_memory_port),
    user: User = Depends(get_current_user),
):
    """内容入库：POST → contents 表 → 异步 AI 管线（RQ）→ 状态回写（API-002/API-016）"""
    if req.content_type not in ("photo", "text", "voice", "article"):
        raise ApiError(ERR_CONTENT_001, "不支持的 content_type", http=422)

    # R4#4（创建端点幂等键）：同用户 client_generated_id 已存在 → 幂等返回既有记录
    # （双击/网络重试不重复入库；photo/voice 既有幂等——perceptual_hash 409 / cos_key——
    #  保留为兜底，见下方去重与 voice 分支）
    # 2026-10-06：查询收敛到 deps.find_alive_content_by_cgid（W1 agent 镜像删除是
    # 第三处同款，棘轮 soft_delete_filter 手抄上升被推破后三处共用一个 helper）。
    if req.client_generated_id:
        existing = find_alive_content_by_cgid(db, user.id, req.client_generated_id)
        if existing is not None:
            # 2026-10-14（台账 §7.25② · 批次 8 续审）：**幂等早退要负责"卡住的自愈"**。
            # 入队发生在主提交（status="processing"）**之后**（见下方 :362-376）⇒ 若那一步失败
            # （RQ/worker 抖动），客户端重试同 `client_generated_id` 只会拿到既有记录、
            # **永不重新入队** ⇒ 该内容永久停在 `processing`（AI 管线永不执行）且无任何告警。
            # 现按 status 分流：仍 processing ⇒ 补一次入队。安全性：`enqueue_unique` 按
            # content 键去重，`process_content` 按 content_id 幂等（其 docstring 明示
            # "重投/超龄重扫重跑安全"）⇒ 重复入队不会产生重复数据。
            if existing.status == "processing":
                logger.warning(
                    "幂等命中但内容仍处 processing ⇒ 补入队（疑似上次入队失败）content=%s",
                    existing.id,
                )
                if existing.content_type in ("voice", "photo"):
                    enqueue_unique(process_content, str(existing.id), str(existing.id))
                else:
                    enqueue_unique(
                        process_content,
                        str(existing.id),
                        str(existing.id),
                        queue_name=QUEUE_LOW,
                        job_timeout=DEFAULT_JOB_TIMEOUT,
                    )
            return ApiResponse(data=_to_out(existing))

    # TD-P3 M4（审查中危）：自供 cos_key 归属/前缀/存在性校验（防跨租户对象拉取）
    if req.cos_key:
        _validate_cos_key(db, user.id, req.cos_key)

    # 去重（Q16）：同用户 perceptual_hash 唯一（仅照片类有哈希；软删记录不参与，
    # 修复：原实现未过滤 deleted_at → 删除后重传同照片被 409 永久拒绝）
    if req.perceptual_hash:
        dup = db.execute(
            select(Content).where(
                Content.user_id == user.id,
                Content.perceptual_hash == req.perceptual_hash,
                Content.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise ApiError(ERR_CONTENT_002, "重复内容（感知哈希已存在）", http=409)

    # 护栏检测（B5b · 2026-08-20 接入普通入库）：reject → 拒绝入库；mask → 打码后入库
    # D10-3（2026-09-25）：改走**策略入口** `llm_ops.moderate`（托管优先、chat 兜底）
    # —— 此前直连 `external.dashscope` 绕过策略选择器；D10-1：判定走 `verdict_action`
    # （先看 pass），不再只认 `action` 键（缺键即静默放行 = fail-open）。
    from app.services.llm_ops.moderate import moderate, verdict_action

    check_text = req.text or ""
    if check_text.strip():
        verdict = moderate(check_text)
        action = verdict_action(verdict)
        if action == "reject":
            reflow_violation(db, verdict)
            raise ApiError(ERR_CONTENT_003, f"内容含敏感信息未保存：{verdict.get('reason', '')}", http=422)
        if action == "mask" and verdict.get("masked_text"):
            req.text = verdict["masked_text"]

    # B5a 集成（Wave4 AgentJ 需求 1 配套）：voice 带 cos_key 时幂等——complete 已建 voice
    # 内容，旧客户端仍会二次调用本端点（saveVoiceContent），按 同用户+同 cos_key 去重返回既有记录
    if req.content_type == "voice" and req.cos_key:
        existing_voice = db.scalar(
            select(Content).where(
                Content.user_id == user.id,
                Content.cos_key == req.cos_key,
                Content.deleted_at.is_(None),
            )
        )
        if existing_voice is not None:
            return ApiResponse(data=_to_out(existing_voice))

    record = Content(
        user_id=user.id,
        content_type=req.content_type,
        text=req.text,
        taken_at=req.taken_at,
        gps_lat=req.gps_lat,
        gps_lng=req.gps_lng,
        perceptual_hash=req.perceptual_hash,
        client_generated_id=req.client_generated_id,
        cos_key=req.cos_key,
        thumbnail_key=req.thumbnail_key,
        extra=req.extra,
        source=req.source,
        # W3（2026-10-08）：agent 镜像的预置 chips（L3 主题）→ tags_json。
        # **仅服务间来源生效**：App 公开端点不因新增字段扩面（老客户端不发 tags，
        # 即便误发也被此处忽略）。管线打标是合并语义，预置标签不会被冲掉。
        tags_json=req.tags if req.source == "agent" else None,
        status="processing",   # AI 管线完成后回写 done（异步）
        # BA1（迁移 f2a3b4c5d6e7）：用户备注（save 系可选上送）
        remark=req.remark,
        # A9（2026-09-09）：原件字节数——客户端声明优先，否则带 cos_key 时实测存储对象
        size_bytes=_resolve_size_bytes(req),
        # BA1：voice 走本端点时 duration 从客户端 extra.duration_ms（毫秒）换算秒——
        # 主落库点在 services/upload/register.py（complete 直建链路），此处为
        # POST /contents 二次调用（B5a saveVoiceContent）兜底对齐
        duration=(
            int(req.extra["duration_ms"]) // 1000
            if req.content_type == "voice"
            and isinstance(req.extra, dict)
            and req.extra.get("duration_ms") is not None
            else None
        ),
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        # 并发冲突（client_generated_id 幂等键 / perceptual_hash 去重）→ 回滚重查
        db.rollback()
        # R4#4：并发同 client_generated_id → 唯一约束冲突 → 幂等返回既有记录
        if req.client_generated_id:
            dup = find_alive_content_by_cgid(db, user.id, req.client_generated_id)
            if dup is not None:
                return ApiResponse(data=_to_out(dup))
        # 审查修复(P1-04)：并发同哈希上传 → 唯一约束冲突 → 回滚重查，返回 409
        dup = db.execute(
            select(Content).where(
                Content.user_id == user.id,
                Content.perceptual_hash == req.perceptual_hash,
                Content.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise ApiError(ERR_CONTENT_002, "重复内容（感知哈希已存在）", http=409) from None
        raise
    db.refresh(record)
    # D08-18（2026-09-25 · 端间一致性）：POST /contents 新建也写变更日志
    # —— 原状创建不写 ⇒ 他端 pull 无源（reconcile 报 missing_on_client 却无 op 可重放）
    sync_writes.log_content_created(db, user.id, str(record.id))

    # B5-01 写路径接入（2026-11-24 收口）：
    # 内容创建成功后走 MemoryWritePort 双写入口。开关 MEMORY_DUAL_WRITE 默认 false
    # ⇒ 只写旧层（no-op shadow），新表不写；开关打开 ⇒ 同事务 savepoint 写 memory_entries。
    # 异常绝不影响内容主产物（与 shadow 写失败降级语义一致）。
    if memory is not None and (record.text or "").strip():
        try:
            receipt = memory.write(
                str(user.id),
                text=record.text,
                evidence=({"type": "content", "id": str(record.id)},),
                idempotency_key=f"content:{record.id}",
                summary=(record.text or "")[:120],
                kind="episode",
            )
            # write() 内部只 flush 不 commit；不提交会随 get_db 关闭回滚 ⇒ 新表永远空。
            db.commit()
            # 影子写降级已编码在 receipt.reason（shadow_write_failed:... /
            # shadow_store_missing），无需把 domain 的 shadow_failed 布尔泄漏到契约。
            if receipt.reason.startswith("shadow"):
                logger.warning("B5 shadow write degraded for content=%s: %s",
                               record.id, receipt.reason)
        except Exception:  # noqa: BLE001 —— 记忆写入是附加层，失败不得回滚内容
            db.rollback()
            logger.warning("B5 memory dual-write failed for content=%s", record.id, exc_info=True)

    # 入队异步 AI 管线（API-016；API 立即返回不阻塞）
    # F4/R5-4#5：enqueue_unique 同 content 键不重复入队（job 级去重）
    #
    # 🚨 2026-10-31（走查实测：新写的文字搜不到）——**优先级原来是反的**。
    # 原实现：voice/photo → 高优（默认队列），text/article → 低优（QUEUE_LOW）。
    # 但实测成本结构恰好相反：
    #   · 照片最贵：`image_caption` 超时 30s × 3 次重试 = 单张 90s，且成批上传；
    #   · 文字最便宜：只有打标 + 向量，秒级。
    # 结果：一批照片把高优队列占满几十小时，**用户刚写的文字排在它们后面**，
    # 内容永远停在 processing ⇒ 搜索搜不到、卡片无标题（现场：队列里 0 job、
    # DB 里 4579 条 >24h 的 processing）。
    # 现改为按**处理成本/用户等待强度**排队：文字(秒级、立刻要能搜到) 走高优；
    # 照片(慢、可后台慢慢来) 走低优；语音居中走低优但带超时兜底（转写有看门狗）。
    if req.content_type in ("text", "article"):
        # R9-B6（2026-09-06）：第 2 个 str(record.id) 是函数参数——enqueue_unique 的 key
        # 只是去重键，缺 args = process_content() 零参 TypeError 秒死（failed 262 条同因）
        enqueue_unique(process_content, str(record.id), str(record.id))
    else:
        enqueue_unique(
            process_content,
            str(record.id),
            str(record.id),
            queue_name=QUEUE_LOW,
            job_timeout=DEFAULT_JOB_TIMEOUT,
        )

    return ApiResponse(data=_to_out(record))


@router.get("", response_model=ApiResponse[Page[ContentOut]])
def list_contents(
    content_id: str | None = None,
    page: PageParams = Depends(pagination_params),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """内容分页列表（API-006 游标分页：数据增删中翻页不错位）

    修复（审查 MAJOR）：原游标仅 created_at，同秒多条翻页错位/重复；
    改为 (created_at, id) 复合游标（id 兜底，UUID 不可比 → 用字符串序）。
    游标格式："<created_at_iso>|<id>"。
    R4#6/#7（分页统一）：limit/cursor 走共享 pagination_params（limit 1..100，cursor 不透明字符串）。
    """
    limit = page.limit
    query = select(Content).where(
        Content.user_id == user.id,
        Content.deleted_at.is_(None),
    ).order_by(Content.created_at.desc(), Content.id.desc())
    # 详情页精确取单条（content_id 为 UUID 字符串；路径 /contents/{id} 已归缩略图端点）
    if content_id:
        query = query.where(Content.id == content_id)

    if page.cursor:
        try:
            cursor_ts_raw, cursor_id = page.cursor.split("|", 1)
        except ValueError:
            # P0-7：游标错误从 CONTENT_003（敏感 422）拆分为独立码 CONTENT_008
            raise ApiError(ERR_CONTENT_008, "游标格式无效", http=422) from None
        # S1-M1 收口：统一走 sync_common.parse_ts（naive 视为 UTC；此前 fromisoformat
        # 裸调，非法游标会 500 且无 naive 处理）
        cursor_dt = parse_ts(cursor_ts_raw)
        if cursor_dt is None:
            raise ApiError(ERR_CONTENT_008, "游标格式无效", http=422)
        # 复合条件：(created_at, id) < (cursor_dt, cursor_id) 元组语义
        query = query.where(
            (Content.created_at < cursor_dt)
            | ((Content.created_at == cursor_dt) & (Content.id < cursor_id))
        )

    items = db.execute(query.limit(limit + 1)).scalars().all()
    has_more = len(items) > limit
    page_items = items[:limit]

    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        # UTC 无 + 号格式，避免 URL 中 + 被解析为空格；拼接 id 兜底同秒
        ts_str = last.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"
        next_cursor = f"{ts_str}|{last.id}"

    return ApiResponse(
        data=Page(
            items=[_attach_thumb(_to_out(c), c, str(user.id)) for c in page_items],
            cursor=next_cursor,
            has_more=has_more,
        )
    )


@router.get("/{content_id}", response_model=ApiResponse[ContentOut])
def get_content_detail(
    content_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """内容详情（2026-09-09 缺口收口：客户端此前用 GET /contents?content_id= 列表过滤替代）

    归属/存在性：不存在 / 已软删 / 非本人 → 统一 404 CONTENT_010
    （复用 load_alive_content，与 favorite/PATCH/waveform 同口径：IDOR 不区分三种情形；
    软删条目回收站走 GET /api/v1/trash）。畸形 ID 同语义 404（uuid4_str，R4#2）。
    路由顺序：本路由定义在 GET "" （列表，L367）之后，空串与路径参数不歧义；
    与 GET /{content_id}/waveform（两段路径）不冲突。
    出参：_to_out 全字段 + photo 条目补缩略图票（_attach_thumb，与列表同兜底）。
    """
    try:
        cid = uuid4_str(content_id)
    except NotFoundError:
        raise ApiError(ERR_CONTENT_010, "内容不存在或无权访问", http=404) from None
    row = load_alive_content(db, user.id, cid)
    return ApiResponse(data=_attach_thumb(_to_out(row), row, str(user.id)))


@router.patch("/{content_id}", response_model=ApiResponse[ContentOut])
def update_content_remark(
    content_id: str,
    req: ContentRemarkUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新内容备注（BB1）：仅 remark 单字段（schema extra="forbid"，越权字段 422）。

    归属校验复用 load_alive_content：非本人/已软删/不存在 → 404 CONTENT_010
    （IDOR 不区分三种情形）；畸形 ID 同语义 404（uuid4_str，R4#2）。
    """
    try:
        uuid4_str(content_id)
    except NotFoundError:
        raise ApiError(ERR_CONTENT_010, "内容不存在或无权访问", http=404) from None
    row = load_alive_content(db, user.id, content_id)
    now = datetime.now(UTC)
    row.remark = req.remark
    # 双向写穿（功能修复波 簇② Q2 拍板）：REST 权威写入**同时**落同步账本 + 变更日志。
    # ① SFV：为后续**离线编辑**建立 LWW 基准——缺它则离线旧备注在 LWW 下"看起来更新"
    #    从而盖掉这次在线新备注（原实现 REST 不写 SFV ⇒ 基准缺失）；
    # ② 变更日志：他端 pull 到这次修改。
    # ⚠️ 如实标注：客户端镜像当前**丢弃 value**（D08-4/P1 未修）⇒「他端自动收敛」要到
    #    D08-4 落地才真正生效，本次只保证**云端**权威版本与 LWW 基准正确。
    sync_writes.write_field_version(
        db,
        user.id,
        entity_type="content",
        entity_id=str(row.id),
        field="remark",
        value=req.remark,
        updated_at=now,
    )
    sync_writes.log_change(
        db,
        user.id,
        sync_writes.SERVER_DEVICE,
        op_type="upsert_field",
        entity_type="content",
        entity_id=str(row.id),
        updated_at=now,
        field="remark",
        value=req.remark,
    )
    db.commit()
    db.refresh(row)
    return ApiResponse(data=_to_out(row))


def _reconcile_events_after_content_delete(db: Session, content_id: str) -> None:
    """内容软删后，同步收拾它挂过的事件（2026-11-01 · 走查 3.6）。

    为什么必须做：时间轴渲染的是 `events`，不是 `contents`。只软删内容时，
    事件与 `event_items` 都还在 ⇒ 卡片继续显示（用户以为"没删掉"），
    点进去又因为成员已删而拿不到内容（空壳）。

    规则：
      ① 摘掉该内容的成员关系（无论事件还有没有别的成员）；
      ② 成员被摘空的事件**直接删除** —— 它只是端侧聚合出来的展示容器，
         没有独立业务价值；`offline_queue` 里的 upsert 记录仍可重放重建。
    仅删除本用户的事件，避免越权（`Event.user_id` 双保险）。
    """
    from sqlalchemy import delete as _delete
    from sqlalchemy import func

    from app.db.models import Event, EventItem

    eids = db.execute(
        select(EventItem.event_id).where(EventItem.content_id == content_id)
    ).scalars().all()
    if not eids:
        return

    db.execute(_delete(EventItem).where(EventItem.content_id == content_id))
    for eid in eids:
        left = db.execute(
            select(func.count()).select_from(EventItem).where(EventItem.event_id == eid)
        ).scalar()
        if not left:
            db.execute(_delete(Event).where(Event.id == eid))
            logger.info("内容 %s 删除后其事件 %s 已无成员，一并删除", content_id, eid)


@router.delete("/{content_id}", response_model=ApiResponse[ContentDeleteOut])
def delete_content(
    content_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """软删内容（W2-1 + 功能修复波 簇② D08-1/2）：走**单一软删写路径** `sync_writes`

    原实现只置 `contents.deleted_at/deleted_by`（不写 `deleted_logs`）⇒ 清理任务
    只认 `deleted_logs` ⇒ **永不彻底清除**，"保留 30 天"承诺在用户路径上未落地。
    `sync_writes.soft_delete_content` 一次做齐四件事：
      ① 置权威表 `deleted_at/deleted_by`（对所有读路径立即 404、回收站可见可恢复）
      ② 写 SFV 墓碑（同步各端）
      ③ **幂等**写 `deleted_logs`（30 天清理真的会选中它）
      ④ 写变更日志（他端 pull 到 delete）
    与 sync `push_ops` 的删除分支**同调同一组原语**（单一软删语义路径）。
    """
    row = load_alive_content(db, user.id, content_id)
    now = datetime.now(UTC)
    sync_writes.soft_delete_content(db, row, user.id, change_ts=now, anchor=now)
    # 2026-11-01（走查 3.6 实测缺陷）：**删了内容，时间轴卡片还在**。
    # 现场：详情页删掉 mangosteen → `DELETE /contents/…` 200、`contents.deleted_at` 已置，
    # 但返回时间轴后卡片照旧（hero 仍 8 条）。原因：时间轴渲染的是 **事件**，
    # 而软删只动 contents，`event_items` 仍指向它 ⇒ 事件成了"空壳卡片"，
    # 点进去也拿不到内容（`_batch_open_content_ids` 会过滤 `deleted_at`）。
    # 处置：把该内容的成员关系摘掉；成员清空的事件（纯聚合产物、无独立价值）一并删除。
    _reconcile_events_after_content_delete(db, str(row.id))
    db.commit()
    return ApiResponse(
        data=ContentDeleteOut(
            content_id=row.id,
            deleted=True,
            permanent_at=now + timedelta(days=TRASH_RETENTION_DAYS),
        )
    )


# ---------- 子包再导出（重构波 B2 拆包）----------
# 子模块在**导入时**把各自的 /api/v1/contents/* 端点注册到共享 router（serializers.router），
# 故必须放在核心端点定义之后导入，以保持路由注册顺序与拆包前一致：
# upload → "" → GET "" → GET/{content_id} → PATCH → DELETE → favorite×3 → waveform。
# 四个 router 在此再导出（main.py 依赖 `from app.api.contents import ...` 三 router 与
# `contents.router`；测试依赖 profile_sensitive_router）。
from app.api.contents.agent import (  # noqa: E402, F401 —— W1 记忆镜像端点
    create_content_for_agent,  # noqa: E402, F401
    delete_content_for_agent_by_cgid,  # noqa: E402, F401
)
from app.api.contents.agent_favorites import (  # noqa: E402, F401 —— #50 App 收藏检索
    agent_search_favorites,  # noqa: E402, F401
)
from app.api.contents.agent_file import (  # noqa: E402, F401 —— T2 服务间端点
    agent_create_collection,
    agent_delete_collection,
    agent_export_markdown,
    agent_find_file,
    agent_link_collection_memory,
)
from app.api.contents.favorites import favorites_router  # noqa: E402, F401
from app.api.contents.file_upload import upload_file  # noqa: E402, F401 —— D1 多类型收件
from app.api.contents.profile_sensitive import profile_sensitive_router  # noqa: E402, F401
from app.api.contents.trash import trash_router  # noqa: E402, F401
from app.api.contents.waveform import get_content_waveform  # noqa: E402, F401
