"""L3 agent-facing endpoints: profile digest, persons, echo candidates.

Plan §3.3 / 45 §6.1. All endpoints use ``agent_service_user`` (shared service
token + X-On-Behalf-Of) and are excluded from the public OpenAPI schema.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from fastapi import Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import make_router
from app.api.deps import agent_service_user
from app.api.rules.echo import peek_today_echo
from app.db.models import User, UserProfile
from app.db.session import get_db
from app.domain.memory.agent_write import (
    ENTRY_ID_RE,
    batch_hash_for,
    close_superseded,
    restore_snapshot,
    supersede_rejection_reason,
    update_summaries,
    valid_evidence,
)
from app.domain.memory.undo import entry_undo_payload
from app.domain.person import PersonRuleError
from app.domain.trust.consent_gate import evaluate
from app.infra.consent import get_consent_port
from app.infra.person import get_person_port
from app.infra.persona import get_persona_port
from app.ports.person import PersonPort
from app.ports.persona import PersonaPort
from app.ports.ports_extra import ConsentPort
from app.schemas.agent_digest import (
    AgentDigestOut,
    AgentDigestSection,
    EchoAgentCandidate,
    EchoAgentRequest,
    EchoAgentResponse,
    PersonAgentCreate,
    PersonAgentOut,
    PersonAgentUpdate,
)
from app.schemas.common import ApiResponse

logger = logging.getLogger(__name__)

router = make_router(prefix="/api/v1", tags=["agent-internal"])


# ---------------------------------------------------------------------------
# T17 写入 wire 契约（backend 侧 L3）——单条与整批共用一份请求/响应模型。
# 写入核心（证据校验 / 幂等键 / 快照回滚 / 摘要更新）已下沉到
# ``app.domain.memory.agent_write``；Pydantic 模型 2026-12-01 起搬到
# ``api/agent_profile_dto``（路由文件 600 行是结构棘轮阈值），这里只留路由编排。
# ---------------------------------------------------------------------------
from app.api.agent_profile_dto import (
    AgentMemoryWriteIn,
    AgentMemoryWriteItem,
    AgentMemoryWriteOut,
    person_out,
)


@router.get(
    "/profile/agent/digest",
    response_model=ApiResponse[AgentDigestOut],
    include_in_schema=False,
)
def agent_profile_digest(
    person_id: str = Query(..., min_length=1, max_length=64),
    consent: ConsentPort = Depends(get_consent_port),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """Return the 8-section projection in three honest states.

    ``insufficient_data`` and ``unavailable`` are 200 responses with an explicit
    status; only a missing service token is an error. This endpoint must never
    answer 4xx just because the user has no profile yet (45 §6.1).
    """
    from app.services.profile_digest import build_agent_digest

    # B6 用途授权：画像投影属 personalization 用途，未授权时不给 Agent 画像内容。
    # 默认不勾 ⇒ 存量用户升级后 Agent 暂时拿不到画像，须在设置里主动开启（产品拍板 2026-11-24）。
    # 走统一 gate evaluate：SCOPE_STATUS 的 enforced 标记参与判定（不再只看授权位）。
    decision = evaluate(consent, str(user.id), "personalization")
    if decision.enforced and not decision.granted:
        return ApiResponse(data=AgentDigestOut(
            status="unavailable",
            text="用户未授权个性化画像用途",
            chars=0,
            sections=[],
        ))

    profile = db.execute(select(UserProfile).where(UserProfile.user_id == user.id)).scalar_one_or_none()
    digest = build_agent_digest(profile.dimensions if profile else None)
    return ApiResponse(
        data=AgentDigestOut(
            status=digest.status,
            text=digest.text,
            chars=digest.chars,
            sections=[AgentDigestSection(name=s.name, text=s.text) for s in digest.sections],
        )
    )


@router.post(
    "/persons/agent",
    response_model=ApiResponse[PersonAgentOut],
    include_in_schema=False,
)
def create_person_for_agent(
    req: PersonAgentCreate,
    consent: ConsentPort = Depends(get_consent_port),
    person_port: PersonPort = Depends(get_person_port),
    persona_port: PersonaPort = Depends(get_persona_port),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """Explicitly user-confirmed person creation.

    B5-03 forbids AI-inferred rows: the service accepts only
    ``user_confirmed|imported`` and never parses ``memories.people`` here.
    """
    # B6 用途授权：人物关系属 personalization 用途，未授权不得新建（与 list/digest 同闸）
    # 统一走 gate evaluate，SCOPE_STATUS.enforced 参与判定。
    decision = evaluate(consent, str(user.id), "personalization")
    if decision.enforced and not decision.granted:
        raise HTTPException(status_code=403, detail={"code": "CONSENT_REQUIRED",
                                                      "message": "未授权个性化画像用途"})
    if not req.confirmed_real_person:
        # 角色卡目录经 L2 端口读取（PersonaPort 已切片，L3 不得直连 domain.impl）
        role_card_names = {str(card.display_name).strip() for card in persona_port.cards()}
        if req.display_name.strip() in role_card_names:
            raise HTTPException(
                status_code=409,
                detail={"code": "PERSON_ROLE_CARD_NAME",
                        "message": "这是角色卡名字，不算生活里的人；如果生活里真有同名的人，请显式确认"},
            )
    try:
        row = person_port.create(
            str(user.id),
            display_name=req.display_name,
            idempotency_key=req.idempotency_key,
            relation=req.relation,
            birth_date=req.birth_date,
            notes=req.notes,
            epistemic="user_confirmed",
            kin_term=req.kin_term,
            preferred_address=req.preferred_address,
            origin=req.origin,
            type_label=req.type_label,
            closeness=req.closeness,
            closeness_overridden=req.closeness_overridden,
            generation_delta=req.generation_delta,
            rank=req.rank,
            side=req.side,
            exchange=req.exchange,
            phase_state=req.phase_state,
            phase_events=req.phase_events,
            valid_from=req.valid_from,
            valid_to=req.valid_to,
        )
    except PersonRuleError as exc:
        raise HTTPException(status_code=422, detail={"code": "PERSON_INVALID", "message": str(exc)}) from exc
    # B5-03 回填是 L3 业务规则（api/rules/person.py）——显式调用，规则可见。
    # savepoint 隔离：回填失败只回滚 savepoint，不撤销刚 flush 的 Person（审判 P0）。
    try:
        from app.api.rules.person import backfill_person_contents

        with db.begin_nested():
            backfill_person_contents(
                db,
                str(user.id),
                person_id=row.person_id,
                display_name=row.display_name,
            )
    except Exception:  # noqa: BLE001 —— 回填失败只回滚 savepoint，Person 保留
        logger.warning("B5-03 person backfill failed for person=%s", row.person_id, exc_info=True)
    db.commit()
    return ApiResponse(data=person_out(row))


@router.post(
    "/echo/agent",
    response_model=ApiResponse[EchoAgentResponse],
    include_in_schema=False,
)
def echo_for_agent(
    req: EchoAgentRequest,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """Read-only echo candidates for the agent's ECHO intent.

    2026-11-25：去掉未使用的 EchoPort 死注入——本端点走 L3 规则层
    (api/rules/echo.py::peek_today_echo) 直接编排 L0 数据原语，EchoPort
    只覆盖 dismiss/preferences 等数据操作，不覆盖候选判定（见契约说明）。


    Reuses the same selection rules as ``get_today_echo`` but via
    ``peek_today_echo``: no EchoHistory row and no message is written here.
    """
    result = peek_today_echo(db, str(user.id))
    items: list[EchoAgentCandidate] = []
    if result:
        items.append(
            EchoAgentCandidate(
                echo_id=str(result.get("fingerprint") or result.get("content_id") or "echo"),
                person_id=req.person_id,
                # peek_today_echo 返回 {content_id, text, taken_at, place, echo_date, fingerprint}，
                # 无 title/subtitle 字段（2026-11-24 审判修正：原 get("title"/"subtitle") 恒走 fallback）
                title=str(result.get("text") or "去年今天"),
                reason="anniversary",
                sensitivity="personal",
                score=0.8,
                why_now=str(result.get("echo_date") or "去年今天"),
            )
        )
    items = items[: req.limit]
    return ApiResponse(data=EchoAgentResponse(items=items, suppressed="" if items else "no_candidate"))


@router.post(
    "/memory/agent",
    response_model=ApiResponse[AgentMemoryWriteOut],
    include_in_schema=False,
)
def write_memory_for_agent(
    req: AgentMemoryWriteIn,
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """B5 合并：Agent 对话记忆**整批原子**写入 canonical 账本（T17）。

    不变量：

    1. **证据铁律**：先校验整批证据，缺 evidence / 全部无效 / LLM 自报
       `message_id` ⇒ ``status='rejected'``（200，不是 422 也不是静默丢弃）。
    2. **整批事务**：任一条失败整批不落盘；commit 前快照 before-image，
       异常时 savepoint + 显式快照回滚，不留半批。
    3. **应用写变更日志**：`memory_change_log` 由本 L3 端点写，绝不依赖模型
       钩子或让 LLM 自己写审计。旧 `record_audit` 保留兼容。
    4. **双幂等键**：`entry_id`（单条跨平台重试）+ `operation_id/batch_hash`
       （整批重试），同输入重跑收敛为单行、单条回执。
    5. **双时间**：`valid_from`（事实生效）与 `recorded_at`（记录时间）分开落库。
    6. **显式摘要更新**：仅当 ``op='update_summary'`` 时进入摘要更新分支（只改
       summary，复用原 evidence，op='update' 审计）；默认 ``op='create'`` 的
       同 entry_id 请求仍是幂等 no-op，绝不覆盖正文——这条防重复写入/防越权
       改写的语义必须保留。
    7. **纠正同事务（#55）**：item 带 ``supersedes=旧entry_id`` 时，写新行与
       关闭旧行（valid_to + superseded_by + correction + change log 'supersede'）
       在同一个事务内完成；旧 id 不存在 / 不属于本人 / 已关闭 ⇒ 整批
       ``status='rejected'``（reason=supersedes_rejected），一行都不落库。

    写入默认开、无 personalization 闸：记用户自己的事是基础功能；agent 拿
    记忆做个性化回复（GET /memory/agent）仍受 personalization 约束。
    """
    from app.db.models.memory import MemoryBatch, MemoryChangeLog, MemoryEntry
    from app.infra.audit import record_audit

    user_id = str(user.id)
    batch_key = batch_hash_for(req, user_id)
    operation_id = req.operation_id or ""

    # --- 幂等：批次回执存在 ⇒ 整批 no-op（不再逐条写） ---
    existing_batch = db.get(MemoryBatch, batch_key)
    if existing_batch is not None:
        return ApiResponse(data=AgentMemoryWriteOut(
            status="idempotent", idempotent=True, operation_id=operation_id,
            batch_hash=batch_key, written=0,
            results=[{"entry_id": e.entry_id, "idempotent": True} for e in req.entries],
        ))

    # --- 显式摘要更新意图：单独分支；无标记的请求永远走下面的 create 幂等路径 ---
    if req.op == "update_summary":
        return ApiResponse(data=AgentMemoryWriteOut(
            **update_summaries(req, db, user_id, batch_key, operation_id)
        ))

    # --- 整批校验（在事务外做，失败绝不产生部分写入） ---
    validated: list[tuple[AgentMemoryWriteItem, list[dict], object]] = []
    rejected_results: list[dict] = []
    reject_reason = "evidence_required"
    for item in req.entries:
        if not ENTRY_ID_RE.match(item.entry_id):
            rejected_results.append({"entry_id": item.entry_id, "status": "rejected", "reason": "invalid_entry_id"})
            continue
        evidence, reason = valid_evidence(item.evidence, db, user_id)
        if not evidence:
            rejected_results.append({
                "entry_id": item.entry_id, "status": "rejected",
                "reason": reason or "missing_evidence",
            })
            continue
        # #55：纠正目标（supersedes）必须在事务外整批校验——旧 id 不存在 /
        # 不属于本人 / 已关闭都显式 rejected，绝不留"新行写了、旧行没关"的中间态。
        sup_reason = supersede_rejection_reason(db, user_id, item)
        if sup_reason:
            reject_reason = "supersedes_rejected"
            rejected_results.append({
                "entry_id": item.entry_id, "status": "rejected", "reason": sup_reason,
            })
            continue
        old_row = db.get(MemoryEntry, item.supersedes) if item.supersedes else None
        validated.append((item, evidence, old_row))
    if rejected_results:
        return ApiResponse(data=AgentMemoryWriteOut(
            status="rejected", reason=reject_reason, rejected=len(rejected_results),
            operation_id=operation_id, batch_hash=batch_key, results=rejected_results,
        ))

    # --- 快照：已存在条目的 before-image，失败时显式回滚 ---
    snapshot: dict[str, dict] = {}
    for item, _, _ in validated:
        old = db.get(MemoryEntry, item.entry_id)
        if old is not None:
            snapshot[item.entry_id] = {
                "text": old.text, "summary": old.summary, "valid_from": old.valid_from,
                "valid_to": old.valid_to, "evidence": list(old.evidence or []),
                "confidence": old.confidence, "sensitivity": old.sensitivity,
            }
    # 被纠正的旧行也要快照：回滚时把 valid_to/superseded_by 复原，否则会留下
    # "旧行已关闭、新行没写成"的状态（正是 #55 要消灭的两条并存/半截修正）。
    for _item, _evidence, old_row in validated:
        if old_row is None:
            continue
        snapshot[old_row.entry_id] = {
            "text": old_row.text, "summary": old_row.summary, "valid_from": old_row.valid_from,
            "valid_to": old_row.valid_to, "superseded_by": old_row.superseded_by,
            "evidence": list(old_row.evidence or []),
            "confidence": old_row.confidence, "sensitivity": old_row.sensitivity,
        }

    written = 0
    results: list[dict] = []
    try:
        with db.begin_nested():
            for item, evidence, old_row in validated:
                if item.entry_id in snapshot:
                    # 同 entry_id 幂等：只回执，不覆盖（跨用户也走这条，防越权改写）。
                    results.append({
                        "entry_id": item.entry_id, "idempotent": True, "status": "idempotent",
                        "superseded": False,
                    })
                    continue
                now = datetime.now(UTC)
                row = MemoryEntry(
                    entry_id=item.entry_id,
                    user_id=user.id,
                    layer=item.layer,
                    kind=item.kind,
                    text=item.text,
                    summary=item.summary,
                    story_arc=item.story_arc,
                    category=item.category,
                    mood=item.mood,
                    topics=list(item.topics or []),
                    valid_from=item.valid_from or now.date(),
                    recorded_at=item.recorded_at or now,
                    evidence=evidence,
                    confidence=item.confidence,
                    sensitivity=item.sensitivity,
                    created_by="agent_merge",
                )
                db.add(row)
                # 应用写 change log（DB trigger/ORM hook 一律不参与）。
                db.add(MemoryChangeLog(
                    user_id=user.id,
                    batch_hash=batch_key,
                    entry_id=item.entry_id,
                    op="insert",
                    before="",
                    after=item.text[:2000],
                    reason=operation_id or "agent_write",
                    evidence=evidence,
                ))
                record_audit(db, user_id, action="memory_written", target=item.entry_id)
                # #55：同一事务内关闭被纠正的旧行（valid_to + superseded_by + 审计）。
                # 任一步抛错都会触发下方整批 rollback + 快照复原，不会留半截修正。
                if old_row is not None:
                    close_superseded(
                        db,
                        user_id=user_id,
                        old_row=old_row,
                        new_entry_id=item.entry_id,
                        batch_key=batch_key,
                        reason=operation_id or "agent_supersede",
                        evidence=evidence,
                    )
                written += 1
                results.append({
                    "entry_id": item.entry_id, "status": "ok",
                    "supersedes": item.supersedes or "", "superseded": old_row is not None,
                })
            db.add(MemoryBatch(batch_hash=batch_key, receipt={
                "operation_id": operation_id,
                "entry_ids": [item.entry_id for item, _, _ in validated],
                "written": written,
            }))
            db.flush()
        db.commit()
    except Exception:  # noqa: BLE001 —— 整批回滚 + 快照复原，绝不留半批
        db.rollback()
        restore_snapshot(db, snapshot)
        logger.exception("B5 memory batch write failed; rolled back whole batch batch_hash=%s", batch_key)
        raise

    all_idempotent = written == 0 and bool(results) and all(
        r.get("idempotent") for r in results
    )
    return ApiResponse(data=AgentMemoryWriteOut(
        entry_id=req.entries[0].entry_id if len(req.entries) == 1 else "",
        status="idempotent" if all_idempotent else "ok",
        idempotent=all_idempotent,
        operation_id=operation_id, batch_hash=batch_key,
        written=written, results=results,
    ))


@router.delete(
    "/memory/agent/{entry_id}",
    response_model=ApiResponse[dict],
    include_in_schema=False,
)
def delete_memory_for_agent(
    entry_id: str,
    superseded_by: str = Query("", max_length=64, description="替代条目 entry_id（修正链）"),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """B5 合并：软删除 + 替代链（T17，不做物理删除）。

    关闭 ``valid_to``、保留 ``superseded_by``，下次 hydrate / Recall Kernel 不会
    复活已修正的旧事实；物理行保留供审计与回滚。应用侧写 correction + change
    log，模型不写。删除用户自己的记忆与写入同属基础功能，默认开、无授权闸。
    """
    from app.db.models.memory import MemoryChangeLog, MemoryCorrection, MemoryEntry

    row = db.get(MemoryEntry, entry_id)
    if row is None or str(row.user_id) != str(user.id):
        return ApiResponse(data={"entry_id": entry_id, "deleted": False})
    if row.valid_to is not None:
        # 已经删过：可撤销性照样要说清楚，否则模型只能猜「这次是不是真的删了」
        return ApiResponse(data={
            "entry_id": entry_id, "deleted": True, "idempotent": True,
            "soft": True,
            **entry_undo_payload(row.valid_to if isinstance(row.valid_to, date) else None),
        })

    today = datetime.now(UTC).date()
    try:
        with db.begin_nested():
            row.valid_to = today
            if superseded_by:
                row.superseded_by = superseded_by
                db.add(MemoryCorrection(
                    user_id=user.id, target_type="entry", target_id=entry_id,
                    field="text", value=superseded_by, reason="agent_supersede",
                ))
            db.add(MemoryChangeLog(
                user_id=user.id,
                batch_hash=f"delete:{entry_id}",
                entry_id=entry_id,
                op="delete",
                before=row.text[:2000],
                after="",
                reason=superseded_by or "agent_purge",
                evidence=list(row.evidence or []),
            ))
            db.flush()
        db.commit()
    except Exception:  # noqa: BLE001 —— 软删除失败整批回滚
        db.rollback()
        logger.exception("B5 memory soft-delete failed entry_id=%s", entry_id)
        raise
    return ApiResponse(data={
        "entry_id": entry_id, "deleted": True, "soft": True,
        "valid_to": today.isoformat(), "superseded_by": superseded_by or None,
        # D-018：把「能不能找回」变成字段，模型照着说，不靠猜
        **entry_undo_payload(today),
    })


@router.get(
    "/persons/agent",
    response_model=ApiResponse[list[PersonAgentOut]],
    include_in_schema=False,
)
def list_persons_for_agent(
    person_id: str = Query("", max_length=64),
    limit: int = Query(50, ge=1, le=100),
    consent: ConsentPort = Depends(get_consent_port),
    person_port: PersonPort = Depends(get_person_port),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """List only live, user-confirmed persons for the on-behalf account."""
    # B6 用途授权：人物关系属 personalization 用途；未授权必须显式 403，不能返回
    # 200 空数组——agent 侧会把 200+[] 当成「确实没有人」，与真实空态同形，
    # 用户永远看不到「去设置开启」的提示（功能缺陷 #53）。
    decision = evaluate(consent, str(user.id), "personalization")
    if decision.enforced and not decision.granted:
        raise HTTPException(status_code=403, detail={"code": "CONSENT_REQUIRED",
                                                      "message": "未授权个性化画像用途"})
    rows = person_port.list(str(user.id), limit=limit)
    # person_id 查询参数此前声明却未使用（审判 nail）：传入时只回该人。
    if person_id:
        rows = [r for r in rows if r.person_id == person_id or r.display_name == person_id]
    return ApiResponse(data=[person_out(row) for row in rows])


@router.patch(
    "/persons/agent/{person_id}",
    response_model=ApiResponse[PersonAgentOut],
    include_in_schema=False,
)
def update_person_for_agent(
    person_id: str,
    req: PersonAgentUpdate,
    consent: ConsentPort = Depends(get_consent_port),
    person_port: PersonPort = Depends(get_person_port),
    persona_port: PersonaPort = Depends(get_persona_port),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """Partial update of one live, user-confirmed person.

    Only explicitly supplied fields move. A name collision is a 409, never a
    silent merge; unknown persons are 404.
    """
    # 统一 gate evaluate：SCOPE_STATUS.enforced 参与判定，行为与旧 is_granted 一致。
    decision = evaluate(consent, str(user.id), "personalization")
    if decision.enforced and not decision.granted:
        raise HTTPException(status_code=403, detail={"code": "CONSENT_REQUIRED",
                                                      "message": "未授权个性化画像用途"})
    if req.display_name is not None:
        # 角色卡目录经 L2 端口读取，不直连 domain.impl
        role_card_names = {str(card.display_name).strip() for card in persona_port.cards()}
        if req.display_name.strip() in role_card_names:
            raise HTTPException(
                status_code=409,
                detail={"code": "PERSON_ROLE_CARD_NAME",
                        "message": "这是角色卡名字，不算生活里的人；更新不能改成角色卡名"},
            )
    try:
        row = person_port.update(
            str(user.id),
            person_id,
            fields=req.model_dump(exclude_unset=True),
        )
    except PersonRuleError as exc:
        message = str(exc)
        if message == "person_not_found":
            raise HTTPException(
                status_code=404,
                detail={"code": "PERSON_NOT_FOUND", "message": message},
            ) from exc
        if message == "duplicate_name":
            raise HTTPException(
                status_code=409,
                detail={"code": "PERSON_DUPLICATE", "message": message},
            ) from exc
        raise HTTPException(
            status_code=422,
            detail={"code": "PERSON_INVALID", "message": message},
        ) from exc
    db.commit()
    return ApiResponse(data=person_out(row))


@router.delete(
    "/persons/agent/{person_id}",
    response_model=ApiResponse[dict],
    include_in_schema=False,
)
def delete_person_for_agent(
    person_id: str,
    person_port: PersonPort = Depends(get_person_port),
    db: Session = Depends(get_db),
    user: User = Depends(agent_service_user),
):
    """Soft-delete and close content links; unknown/already deleted is 404."""
    if not person_port.soft_delete(str(user.id), person_id):
        raise HTTPException(status_code=404, detail={"code": "PERSON_NOT_FOUND", "message": "person not found"})
    db.commit()
    return ApiResponse(data={"person_id": person_id, "deleted": True})
