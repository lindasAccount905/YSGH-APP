"""B5-02 read model: four B5 layers projected into one ``MemorySnapshot``.

This module is the only place that turns ORM rows into the agent-facing snapshot.
It never writes. ``ok`` means at least one real layer has content;
``insufficient_data`` means the account exists but has nothing yet; ``unavailable``
is reserved for a store failure (the API catches exceptions and returns it).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.content import Content
from app.db.models.memory import MemoryCorrection, MemoryEntry, MemoryFactClaim
from app.db.models.profile import UserProfile
from app.infra.query_helpers import alive_clause
from app.ports.memory import Correction, MemorySnapshot, NarrativeEpisode
from app.ports.ports_extra import VaultPort
from app.services.profile_digest import build_agent_digest

NARRATIVE_LIMIT = 5
CORRECTION_LIMIT = 10
ASSET_LIMIT = 8


@dataclass(frozen=True)
class MemoryStats:
    """Canonical ledger 统计（T16）——供 `get_memory_stats` 直接消费。

    与 narrative snapshot 同源同事务，避免"列表说有 5 条、统计说 0 条"的口径
    分裂。``status='unavailable'`` 是显式失败态，绝不退化成全 0 的假空账本。
    ``active_entries`` 与三类标签分布都排除 ``sensitivity='forbidden'``：
    统计只给可用行，不把禁写内容的存在感泄露到概览里。
    """

    status: str = "ok"
    total_entries: int = 0
    active_entries: int = 0
    narrative_count: int = 0
    fact_claim_count: int = 0
    corrections: int = 0
    assets: int = 0
    earliest_valid_from: str = ""
    latest_recorded_at: str = ""
    category_counts: dict[str, int] = field(default_factory=dict)
    mood_distribution: dict[str, int] = field(default_factory=dict)
    topic_distribution: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "total_entries": self.total_entries,
            "active_entries": self.active_entries,
            "narrative_count": self.narrative_count,
            "fact_claim_count": self.fact_claim_count,
            "corrections": self.corrections,
            "assets": self.assets,
            "earliest_valid_from": self.earliest_valid_from,
            "latest_recorded_at": self.latest_recorded_at,
            "category_counts": self.category_counts,
            "mood_distribution": self.mood_distribution,
            "topic_distribution": self.topic_distribution,
        }


@dataclass(frozen=True)
class RawMemory:
    narrative: tuple[NarrativeEpisode, ...] = ()
    corrections: tuple[Correction, ...] = ()
    digest: dict | None = None
    assets: tuple[dict, ...] = ()
    note: str = ""


def _episode(row: Any) -> NarrativeEpisode:
    evidence = tuple(
        str(item.get("id") or item.get("content_id") or "")
        for item in (row.evidence or ())
        if isinstance(item, dict) and (item.get("id") or item.get("content_id"))
    )
    valid_from = row.valid_from.isoformat() if isinstance(row.valid_from, date) else str(row.valid_from or "")
    return NarrativeEpisode(
        entry_id=row.entry_id,
        text=row.text,
        evidence=evidence,
        valid_from=valid_from,
        story_arc=row.story_arc or "",
    )


def build_snapshot(user_id: str, raw: RawMemory) -> MemorySnapshot:
    has_real_layer = bool(raw.narrative or raw.corrections or raw.assets)
    digest_ok = bool(raw.digest and raw.digest.get("status") == "ok")
    status = "ok" if (has_real_layer or digest_ok) else "insufficient_data"
    return MemorySnapshot(
        user_id=user_id,
        status=status,
        narrative=raw.narrative,
        corrections=raw.corrections,
        digest=raw.digest,
        asset_index=raw.assets,
        note=raw.note,
    )


def unavailable_snapshot(user_id: str, note: str = "store_unavailable") -> MemorySnapshot:
    return MemorySnapshot(user_id=user_id, status="unavailable", note=note)


def read_snapshot(
    db: Session, user_id: str, *, vault_port: VaultPort | None = None
) -> MemorySnapshot:
    profile = db.execute(select(UserProfile).where(UserProfile.user_id == user_id)).scalar_one_or_none()
    digest = build_agent_digest(profile.dimensions if profile else None)
    digest_ok = digest.status == "ok"  # 供下方 note 判定：digest 本身即一层真实记忆
    digest_payload = {
        "status": digest.status,
        "text": digest.text,
        "chars": digest.chars,
        "sections": [{"name": s.name, "text": s.text} for s in digest.sections],
    }

    entries = list(
        db.execute(
            select(MemoryEntry)
            .where(
                MemoryEntry.user_id == user_id,
                MemoryEntry.layer == "narrative",
                MemoryEntry.valid_to.is_(None),
                MemoryEntry.sensitivity != "forbidden",
            )
            .order_by(MemoryEntry.recorded_at.desc())
            .limit(NARRATIVE_LIMIT)
        ).scalars()
    )
    corrections = list(
        db.execute(
            select(MemoryCorrection)
            .where(MemoryCorrection.user_id == user_id)
            .order_by(MemoryCorrection.created_at.desc())
            .limit(CORRECTION_LIMIT)
        ).scalars()
    )
    # B6 保险箱：锁住的内容不进记忆快照 assets（/memory/agent 与本地读模型共用）。
    # 必须先过滤再 LIMIT——否则最新 8 条全锁会让第 9/10 条可见内容永远拿不到
    # （审判 nail：明明有可见记忆却对 agent 谎称 insufficient_data）。
    # Vault 由 L3 注入（L1 只认 L2 Protocol，不直调 service / infra）。
    # 三态：未注入 = 无保险箱概念（纯 domain 测试）；空集合 = 无锁定内容；
    # 读取异常 = fail-closed，不返回任何 asset 原文。原代码用 None 表异常但
    # `if vaulted:` 对 None 为假，实际 fail-open——这里用显式布尔钉死。
    vaulted: frozenset[str] = frozenset()
    vault_read_failed = False
    if vault_port is not None:
        try:
            vaulted = vault_port.locked_ids(user_id)
        except Exception:  # noqa: BLE001 —— 保险箱读失败 fail-closed
            vault_read_failed = True
    assets_q = (
        select(Content)
        .where(Content.user_id == user_id, alive_clause(Content), Content.text.is_not(None))
        .order_by(Content.created_at.desc())
    )
    if vault_read_failed:
        assets_q = assets_q.where(False)  # 读保险箱失败 ⇒ 零 assets，fail-closed
    elif vaulted:
        assets_q = assets_q.where(Content.id.notin_(vaulted))
    assets = list(db.execute(assets_q.limit(ASSET_LIMIT)).scalars())

    raw = RawMemory(
        narrative=tuple(_episode(row) for row in entries),
        corrections=tuple(
            Correction(target_type=row.target_type, target_id=row.target_id, field=row.field, value=row.value)
            for row in corrections
        ),
        digest=digest_payload,
        assets=tuple(
            {
                "content_id": row.id,
                "text": (row.text or "")[:200],
                "taken_at": row.taken_at.isoformat() if isinstance(row.taken_at, datetime) else "",
            }
            for row in assets
            if row.text
        ),
        # digest 本身就是一层真实记忆：digest=ok 时不能同时声称 empty_account
        # （审判 nail：口径自相矛盾会让 agent 误判用户没有任何记忆）
        note="empty_account" if not entries and not corrections and not assets and not digest_ok else "",
    )
    return build_snapshot(user_id, raw)


def narrative_snapshot_rows(db: Session | None, user_id: str, limit: int = NARRATIVE_LIMIT) -> list[dict]:
    """ enriched narrative rows（T16）——字段完整版，供 `get_recent_memories`。

    与 `read_snapshot` 的 `narrative`（精简版）同源同过滤条件：active、
    non-forbidden、按 recorded_at 倒序。敏感观察期由 API 层的 consent 闸统一处理，
    这里不重复判定，避免两处口径漂移。

    ``limit`` 由调用方决定（``/memory/agent`` 的 query 参数，1-100）；默认值仍是
    ``NARRATIVE_LIMIT``，供不需要更多条数的调用方保持旧口径。注意不要用它去改
    `read_snapshot` 的注入快照条数——那条链路要控制 prompt 长度。
    """
    if db is None:
        return []
    rows = list(
        db.execute(
            select(MemoryEntry)
            .where(
                MemoryEntry.user_id == user_id,
                MemoryEntry.layer == "narrative",
                MemoryEntry.valid_to.is_(None),
                MemoryEntry.sensitivity != "forbidden",
            )
            .order_by(MemoryEntry.recorded_at.desc())
            .limit(limit)
        ).scalars()
    )
    return [row.as_agent_snapshot() for row in rows]


def compute_stats(db: Session | None, user_id: str) -> MemoryStats:
    """从 canonical 六表派生统计（T16），不做任何写操作。

    数据库不可用时返回 ``status='unavailable'`` 而不是全 0——全 0 会被 agent
    误读成"用户没有任何记忆"，正是三态契约要消灭的假阳性。
    """
    if db is None:
        return MemoryStats(status="unavailable")
    try:
        entry_rows = db.execute(
            select(
                func.count().label("total"),
                func.count(MemoryEntry.valid_to).label("closed"),
                func.min(MemoryEntry.valid_from).label("earliest"),
                func.max(MemoryEntry.recorded_at).label("latest"),
            ).where(MemoryEntry.user_id == user_id)
        ).one()
        narrative = db.execute(
            select(func.count()).select_from(MemoryEntry).where(
                MemoryEntry.user_id == user_id, MemoryEntry.layer == "narrative"
            )
        ).scalar_one()
        active = db.execute(
            select(func.count()).select_from(MemoryEntry).where(
                MemoryEntry.user_id == user_id,
                MemoryEntry.valid_to.is_(None),
                MemoryEntry.superseded_by.is_(None),
                MemoryEntry.sensitivity != "forbidden",
            )
        ).scalar_one()
        category_rows = db.execute(
            select(MemoryEntry.category, func.count())
            .where(
                MemoryEntry.user_id == user_id,
                MemoryEntry.valid_to.is_(None),
                MemoryEntry.superseded_by.is_(None),
                MemoryEntry.sensitivity != "forbidden",
            )
            .group_by(MemoryEntry.category)
        ).all()
        mood_rows = db.execute(
            select(MemoryEntry.mood, func.count())
            .where(
                MemoryEntry.user_id == user_id,
                MemoryEntry.valid_to.is_(None),
                MemoryEntry.superseded_by.is_(None),
                MemoryEntry.sensitivity != "forbidden",
            )
            .group_by(MemoryEntry.mood)
        ).all()
        topic_rows = db.execute(
            select(MemoryEntry.topics).where(
                MemoryEntry.user_id == user_id,
                MemoryEntry.valid_to.is_(None),
                MemoryEntry.superseded_by.is_(None),
                MemoryEntry.sensitivity != "forbidden",
            )
        ).scalars().all()
        claims = db.execute(
            select(func.count()).select_from(MemoryFactClaim).where(
                MemoryFactClaim.user_id == user_id
            )
        ).scalar_one()
        corrections = db.execute(
            select(func.count()).select_from(MemoryCorrection).where(
                MemoryCorrection.user_id == user_id
            )
        ).scalar_one()
        assets = db.execute(
            select(func.count()).select_from(Content).where(
                Content.user_id == user_id, alive_clause(Content), Content.text.is_not(None)
            )
        ).scalar_one()
    except Exception:  # noqa: BLE001 —— 存储失败必须显式 unavailable
        return MemoryStats(status="unavailable")

    total = int(entry_rows.total or 0)
    category_counts: dict[str, int] = {}
    for category, count in category_rows:
        key = str(category or "未分类")
        category_counts[key] = category_counts.get(key, 0) + int(count or 0)
    mood_distribution: dict[str, int] = {}
    for mood, count in mood_rows:
        key = str(mood or "未标注")
        mood_distribution[key] = mood_distribution.get(key, 0) + int(count or 0)
    topic_counts: Counter[str] = Counter()
    for topics in topic_rows:
        for topic in topics or []:
            text = str(topic).strip()
            if text:
                topic_counts[text] += 1
    return MemoryStats(
        status="ok",
        total_entries=total,
        active_entries=int(active or 0),
        narrative_count=int(narrative or 0),
        fact_claim_count=int(claims or 0),
        corrections=int(corrections or 0),
        assets=int(assets or 0),
        earliest_valid_from=(
            entry_rows.earliest.isoformat() if isinstance(entry_rows.earliest, date) else ""
        ),
        latest_recorded_at=(
            entry_rows.latest.isoformat() if isinstance(entry_rows.latest, datetime) else ""
        ),
        category_counts=category_counts,
        mood_distribution=mood_distribution,
        topic_distribution=dict(topic_counts),
    )


__all__ = [
    "MemoryStats",
    "RawMemory",
    "build_snapshot",
    "compute_stats",
    "narrative_snapshot_rows",
    "read_snapshot",
    "unavailable_snapshot",
]
