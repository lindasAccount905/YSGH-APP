"""Agent profile DTO adapters: ORM row → wire DTO, kept out of the route file.

2026-12-01：`AgentMemoryWrite*` 三个 Pydantic 模型从 `agent_profile.py` 搬到这里。
原因：路由文件 600 行是结构棘轮阈值，写模型 + 路由放一起会持续膨胀；
DTO/请求模型与路由分离后，`agent_profile.py` 回到 577 行，路由只留业务。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.agent_digest import PersonAgentOut


def person_out(row) -> PersonAgentOut:
    """L2 契约 DTO：person_id 是 str（不再是 ORM 的 UUID 列 .id）。"""
    return PersonAgentOut(
        person_id=row.person_id,
        display_name=row.display_name,
        relation=row.relation,
        birth_date=row.birth_date,
        source=row.source,
        confidence=float(row.confidence or 1.0),
        kin_term=row.kin_term,
        preferred_address=row.preferred_address,
        origin=row.origin,
        type_label=list(row.type_label or []),
        closeness=row.closeness,
        closeness_overridden=row.closeness_overridden,
        generation_delta=row.generation_delta,
        rank=row.rank,
        side=row.side,
        exchange=row.exchange,
        phase_state=row.phase_state,
        phase_events=list(row.phase_events or []),
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        effective_state=row.effective_state,
    )


class AgentMemoryWriteItem(BaseModel):
    """一条 canonical 写入项；字段名沿用 MemoryWriteIn，额外补双时间与幂等键。"""

    model_config = ConfigDict(extra="forbid")

    entry_id: str = Field(min_length=1, max_length=64, pattern=r"^m_[0-9a-f]{12}$")
    person_id: str = Field(default="p1", max_length=64)
    # create 路径仍要求非空（由 AgentMemoryWriteIn._require_text_for_create 校验，
    # 保持 422）；update_summary 路径忽略 text，故允许省略。
    text: str = Field(default="", max_length=4000)
    kind: Literal["episode", "impression", "story_segment", "emotion_trace"] = "episode"
    layer: Literal["narrative", "fact_claim"] = "narrative"
    evidence: list[dict] = Field(default_factory=list)
    valid_from: date | None = None
    recorded_at: datetime | None = None
    summary: str = Field(default="", max_length=120)
    story_arc: str = Field(default="", max_length=200)
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    sensitivity: Literal["normal", "sensitive", "forbidden"] = "normal"
    category: Literal["情绪", "事件", "想法", "灵感", "人物", "地点", "待分类"] | None = None
    mood: str | None = Field(default=None, max_length=20)
    topics: list[str] = Field(default_factory=list, max_length=10)
    operation_id: str | None = Field(default=None, max_length=128)
    # #55：纠正旧记忆时的目标旧条目。形状不在此处用 pattern 拦——旧 id 非法/
    # 不存在/不属于本人必须是业务拒绝（200 + rejected + reason），不是 schema 422，
    # 否则 agent 侧只会看到"契约错误"，不知道是纠正目标找不到。
    supersedes: str = Field(default="", max_length=64)


class AgentMemoryWriteIn(BaseModel):
    """整批写入请求；单条旧形状自动包成一项。

    ``op`` 是**显式意图标记**，默认 ``create`` 保持历史幂等语义（同 entry_id
    只回执、不覆盖任何字段）。只有显式传 ``op='update_summary'`` 才走摘要
    更新分支：同 entry_id 仅覆盖 ``summary``，text/evidence/valid_from 一律
    不可改。这样跨平台重试（不带标记）与真正的摘要更新不会互相误伤。
    """

    model_config = ConfigDict(extra="forbid")

    entries: list[AgentMemoryWriteItem] = Field(default_factory=list, min_length=1, max_length=100)
    op: Literal["create", "update_summary"] = "create"
    operation_id: str | None = Field(default=None, max_length=128)
    batch_hash: str | None = Field(default=None, max_length=64)

    @model_validator(mode="before")
    @classmethod
    def _wrap_single(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        data = dict(values)
        if "entries" not in data:
            # 单条旧形状：把批次级字段从 item 里提出来，避免 extra=forbid 把
            # op/batch_hash 判为未知字段（B 链 update_memory_summary 会带 op）。
            item = dict(data)
            wrapped: dict[str, object] = {"entries": [item]}
            for key in ("op", "operation_id", "batch_hash"):
                if key in item:
                    wrapped[key] = item.pop(key)
            return wrapped
        return data

    @model_validator(mode="after")
    def _require_text_for_create(self) -> AgentMemoryWriteIn:
        """create 路径必须带正文（422），update_summary 路径不需要。"""
        if self.op == "create":
            for entry in self.entries:
                if not entry.text.strip():
                    raise ValueError("text 不能为空（create 路径；update_summary 无需正文）")
        return self


class AgentMemoryWriteOut(BaseModel):
    """逐条结果 + 整批回执；单条字段保持旧名以兼容已上线工具。"""

    entry_id: str = ""
    status: Literal["ok", "rejected", "idempotent", "updated"] = "ok"
    reason: str = ""
    idempotent: bool = False
    operation_id: str = ""
    batch_hash: str = ""
    written: int = 0
    rejected: int = 0
    results: list[dict] = Field(default_factory=list)
