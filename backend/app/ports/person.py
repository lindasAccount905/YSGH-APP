"""PersonPort: only user-confirmed persons; no AI-inferred rows."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Protocol, runtime_checkable

from app.ports.person_relations import ORIGIN_DEFAULT, SIDE_DEFAULT, UNEVALUATED

Epistemic = Literal["user_confirmed", "imported"]


@dataclass(frozen=True)
class Person:
    person_id: str
    user_id: str
    display_name: str
    relation: str = "other"
    birth_date: date | None = None
    source: str = "user"
    confidence: float = 1.0
    epistemic: Epistemic = "user_confirmed"
    # 第25项六维（增量；relation 老列仍是不受缘起影响的兼容显示标签）。
    kin_term: str | None = None
    preferred_address: str | None = None
    origin: str = ORIGIN_DEFAULT
    type_label: list[str] = field(default_factory=list)
    closeness: int | None = None
    closeness_overridden: bool = False
    generation_delta: int = 0
    rank: str | None = None
    side: str = SIDE_DEFAULT
    exchange: dict | None = None
    phase_state: dict | None = None
    phase_events: list[dict] = field(default_factory=list)
    valid_from: date | None = None
    valid_to: date | None = None
    # 运行时派生、不落库；由 adapter 用 domain 纯函数计算后塞入 DTO。
    effective_state: str = UNEVALUATED


@runtime_checkable
class PersonPort(Protocol):
    def get(self, user_id: str, person_id: str) -> Person | None: ...

    # §3.2 的 cursor 分页在真实查询里不存在（只有 limit）——删掉而非伪造。
    def list(self, user_id: str, *, limit: int = 50) -> list[Person]: ...

    # P-10：称谓表专用排序（closeness 近的在前，同档最近更新在前），
    # 与通用 list 的创建时间倒序分开，避免改坏人物列表的既有顺序。
    def list_kin(self, user_id: str, *, limit: int = 50) -> list[Person]: ...

    # 参数与 L1 create_person / L0 adapter 三处对齐：user_id 单独传，不把整个 DTO 塞进来
    # （DTO 里的 person_id 由 DB 生成，调用方不该提供）。
    # list 入参用 None 而非 [] 作默认，避免可变默认参数；实现侧统一归一为空列表。
    def create(
        self,
        user_id: str,
        *,
        display_name: str,
        idempotency_key: str,
        relation: str = "other",
        birth_date: date | None = None,
        notes: str = "",
        source: str = "user",
        epistemic: str = "user_confirmed",
        kin_term: str | None = None,
        preferred_address: str | None = None,
        origin: str = ORIGIN_DEFAULT,
        type_label: list[str] | None = None,
        closeness: int | None = None,
        closeness_overridden: bool = False,
        generation_delta: int = 0,
        rank: str | None = None,
        side: str = SIDE_DEFAULT,
        exchange: dict | None = None,
        phase_state: dict | None = None,
        phase_events: list[dict] | None = None,
        valid_from: date | None = None,
        valid_to: date | None = None,
    ) -> Person: ...

    def soft_delete(self, user_id: str, person_id: str) -> bool: ...

    def update(self, user_id: str, person_id: str, *, fields: dict) -> Person: ...
