"""Agent-facing DTOs for L3 endpoints.

The wire truth for agent ↔ backend lives in ``shared/contracts``. These Pydantic
models mirror the same fields for FastAPI schema generation; a contract test
asserts the field sets never diverge.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ports.person_relations import (
    CLOSENESS_MAX,
    CLOSENESS_MIN,
    MAX_PHASE_EVENTS,
    MAX_TYPE_LABEL,
    ORIGIN_DEFAULT,
    SIDE_DEFAULT,
    UNEVALUATED,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentDigestSection(_Strict):
    name: str
    text: str


class AgentDigestOut(_Strict):
    status: Literal["ok", "insufficient_data", "unavailable"]
    text: str = ""
    chars: int = Field(default=0, ge=0, le=600)
    sections: list[AgentDigestSection] = Field(default_factory=list)


class PersonAgentCreate(_Strict):
    idempotency_key: str = Field(min_length=8, max_length=64)
    display_name: str = Field(min_length=1, max_length=80)
    confirmed_real_person: bool = False
    relation: str = Field(default="other", max_length=32)
    birth_date: date | None = None
    notes: str = Field(default="", max_length=2000)
    # 第25项六维：上限/默认取 ports 单一真源；取值域合法性由 domain 纯校验兜底 → 422。
    kin_term: str | None = Field(default=None, max_length=80)
    preferred_address: str | None = Field(default=None, max_length=40)
    origin: str = Field(default=ORIGIN_DEFAULT, max_length=24)
    type_label: list[str] = Field(default_factory=list, max_length=MAX_TYPE_LABEL)
    closeness: int | None = Field(default=None, ge=CLOSENESS_MIN, le=CLOSENESS_MAX)
    closeness_overridden: bool = False
    generation_delta: int = 0
    rank: str | None = Field(default=None, max_length=16)
    side: str = Field(default=SIDE_DEFAULT, max_length=16)
    exchange: dict | None = None
    phase_state: dict | None = None
    phase_events: list[dict] = Field(default_factory=list, max_length=MAX_PHASE_EVENTS)
    valid_from: date | None = None
    valid_to: date | None = None


class PersonAgentOut(_Strict):
    person_id: str
    display_name: str
    relation: str
    birth_date: date | None = None
    source: str = "user"
    confidence: float = 1.0
    kin_term: str | None = None
    preferred_address: str | None = None
    origin: str = ORIGIN_DEFAULT
    type_label: list[str] = Field(default_factory=list)
    closeness: int | None = None
    closeness_overridden: bool = False
    generation_delta: int = 0
    rank: str | None = None
    side: str = SIDE_DEFAULT
    exchange: dict | None = None
    phase_state: dict | None = None
    phase_events: list[dict] = Field(default_factory=list)
    valid_from: date | None = None
    valid_to: date | None = None
    effective_state: str = UNEVALUATED


class PersonAgentUpdate(_Strict):
    """Partial update; absent fields stay untouched.

    ``exclude_unset`` is enforced by the endpoint; ``None`` clears nullable
    fields only where the domain allows it.
    """

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    relation: str | None = Field(default=None, max_length=32)
    birth_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    kin_term: str | None = Field(default=None, max_length=80)
    preferred_address: str | None = Field(default=None, max_length=40)
    origin: str | None = Field(default=None, max_length=24)
    type_label: list[str] | None = Field(default=None, max_length=MAX_TYPE_LABEL)
    closeness: int | None = Field(default=None, ge=CLOSENESS_MIN, le=CLOSENESS_MAX)
    closeness_overridden: bool | None = None
    generation_delta: int | None = None
    rank: str | None = Field(default=None, max_length=16)
    side: str | None = Field(default=None, max_length=16)
    exchange: dict | None = None
    phase_state: dict | None = None
    phase_events: list[dict] | None = Field(default=None, max_length=MAX_PHASE_EVENTS)
    valid_from: date | None = None
    valid_to: date | None = None


class EchoAgentRequest(_Strict):
    person_id: str = Field(min_length=1, max_length=64)
    local_date: date
    limit: int = Field(default=1, ge=1, le=5)


class EchoAgentCandidate(_Strict):
    echo_id: str
    person_id: str
    title: str
    reason: Literal["anniversary", "season", "place", "person", "topic"]
    sensitivity: Literal["public", "personal", "sensitive", "critical"]
    score: float = Field(ge=0.0, le=1.0)
    why_now: str


class EchoAgentResponse(_Strict):
    items: list[EchoAgentCandidate] = Field(default_factory=list)
    suppressed: str = ""


class AgentDigestStatusOut(_Strict):
    """Internal health shape for agent adapters; never a 4xx for missing profile."""

    status: Literal["ok", "insufficient_data", "unavailable"]
    chars: int = 0
    sections: int = 0


# ---------------------------------------------------------------- B5 memory write
class MemoryWriteIn(_Strict):
    """Agent-side canonical memory write (B5 merge). entry_id is agent-generated m_<hex>."""
    entry_id: str = Field(min_length=1, max_length=64, pattern=r"^m_[0-9a-f]{12}$")
    person_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=4000)
    kind: Literal["episode", "impression", "story_segment", "emotion_trace"] = "episode"
    layer: Literal["narrative", "fact_claim"] = "narrative"
    evidence: list[dict] = Field(default_factory=list, min_length=1)
    valid_from: date | None = None
    summary: str = Field(default="", max_length=120)
    story_arc: str = Field(default="", max_length=200)
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    sensitivity: Literal["normal", "sensitive", "forbidden"] = "normal"
    category: Literal["情绪", "事件", "想法", "灵感", "人物", "地点", "待分类"] | None = None
    mood: str | None = Field(default=None, max_length=20)
    topics: list[str] = Field(default_factory=list, max_length=10)


class MemoryWriteOut(_Strict):
    entry_id: str
    idempotent: bool = False
    status: Literal["ok", "rejected"] = "ok"
    reason: str = ""
