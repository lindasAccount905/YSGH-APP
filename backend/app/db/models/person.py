"""B5-03: user-confirmed persons + content_persons relation.

Rules:
  * only ``user_confirmed`` or ``imported`` epistemology; no AI-inferred rows;
  * content_persons keeps validity windows; on databases without btree_gist we
    fall back to two columns + a partial unique index (the migration owns that
    branch, the ORM declares the same columns either way);
  * nothing here is read by the agent directly — only via L3 endpoints.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, SmallInteger, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models._base import _uuid
from app.db.session import Base


class Person(Base):
    __tablename__ = "persons"
    __table_args__ = (
        Index("ix_persons_user_deleted", "user_id", "deleted_at"),
        Index("ix_persons_user_name_norm", "user_id", "name_norm"),
    )

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, default=_uuid, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"))
    display_name: Mapped[str] = mapped_column(String(80))
    name_norm: Mapped[str] = mapped_column(String(80))
    relation: Mapped[str] = mapped_column(String(32), default="other", server_default=text("'other'"))

    # 第25项 T02：六维新列（增量，relation 与 RELATIONS 五值枚举保持不动）。
    # 类型/nullable/default 严格对应增量架构 §1.1；派生列 closeness_band / effective_state 不落库。
    # D1 缘起：10 值有限枚举，内部默认码 other_unknown；具体类型走开放 type_label。
    origin: Mapped[str] = mapped_column(
        String(24), nullable=False, default="other_unknown", server_default=text("'other_unknown'")
    )
    type_label: Mapped[list | None] = mapped_column(
        JSONB, nullable=True, default=list, server_default=text("'[]'::jsonb")
    )
    # D2 差序圈层：C 0..9，NULL=未评估；弱默认只作复述起点、不写列（已拍板 #4）。
    closeness: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    closeness_overridden: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # D3 辈分：+n 长辈 / -n 晚辈 / 0 平辈；rank 存用户原话标签。
    generation_delta: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default=text("0"))
    rank: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # D4 内外宗支：内部默认码 na。
    side: Mapped[str] = mapped_column(String(16), nullable=False, default="na", server_default=text("'na'"))
    # D5 交往法则：4 必填主轴 + 选填子对象；NULL=未记录。
    exchange: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # D6 时态：缘起驱动状态机当前态 + 强度事件数组；phase_events NOT NULL / '[]'。
    phase_state: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    phase_events: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    # 中文称呼本期只存用户原话（25D），不反推；整体有效期独立于 D6 每段/事件窗口。
    kin_term: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # P-10：助手该怎么称呼这个人（"老妈"），与 kin_term（用户怎么说）分开存。
    preferred_address: Mapped[str | None] = mapped_column(String(40), nullable=True)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    source: Mapped[str] = mapped_column(String(32), default="user", server_default=text("'user'"))
    confidence: Mapped[float] = mapped_column(Float, default=1.0, server_default=text("1.0"))
    epistemic: Mapped[str] = mapped_column(String(32), default="user_confirmed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ContentPerson(Base):
    __tablename__ = "content_persons"
    __table_args__ = (
        Index("ix_content_persons_person_active", "person_id", "valid_to"),
        Index("ix_content_persons_content_active", "content_id", "valid_to"),
    )

    content_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("persons.id", ondelete="CASCADE"), primary_key=True
    )
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    epistemic: Mapped[str] = mapped_column(String(32), default="user_confirmed")
    source: Mapped[str] = mapped_column(String(32), default="user", server_default=text("'user'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


__all__ = ["ContentPerson", "Person"]
