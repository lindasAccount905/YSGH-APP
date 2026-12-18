"""L0 infrastructure adapter for PersonPort (L2 slice 8).

The L1 domain/person layer owns the business rules (epistemic validation,
name normalization, never infer a new person). This adapter binds the request
session and translates ORM rows into the L2 Person DTO — it does not reimplement
those rules.

Contract corrections vs §3.2: ``list`` had a cursor parameter that the real
query never supported (limit-only); removed rather than faking pagination.
"""
from __future__ import annotations

from datetime import date

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Person as PersonRow
from app.db.session import get_db
from app.domain.person import create_person, list_persons, soft_delete_person, update_person
from app.domain.person.relations_model import derive_effective_state
from app.domain.person.service import list_kin_persons
from app.infra.query_helpers import alive_clause  # 结构棘轮：软删过滤走公共 helper
from app.ports.person import Person, PersonPort
from app.ports.person_relations import ORIGIN_DEFAULT, SIDE_DEFAULT


def _to_dto(row: PersonRow) -> Person:
    return Person(
        person_id=str(row.id),
        user_id=str(row.user_id),
        display_name=row.display_name,
        relation=row.relation,
        birth_date=row.birth_date,
        source=row.source,
        confidence=float(row.confidence),
        epistemic=row.epistemic,
        kin_term=row.kin_term,
        preferred_address=row.preferred_address,
        origin=row.origin,
        type_label=list(row.type_label or []),
        closeness=row.closeness,
        closeness_overridden=bool(row.closeness_overridden),
        generation_delta=row.generation_delta,
        rank=row.rank,
        side=row.side,
        exchange=row.exchange,
        phase_state=row.phase_state,
        phase_events=list(row.phase_events or []),
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        effective_state=derive_effective_state(row.origin, row.phase_state, row.phase_events, row.closeness),
    )


class DbPersonAdapter:
    """Persistence-backed PersonPort. Session-bound per request via DI."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get(self, user_id: str, person_id: str) -> Person | None:
        row = self._db.execute(
            select(PersonRow).where(
                PersonRow.id == person_id,
                PersonRow.user_id == user_id,
                alive_clause(PersonRow),
            )
        ).scalar_one_or_none()
        return _to_dto(row) if row is not None else None

    def list(self, user_id: str, *, limit: int = 50) -> list[Person]:
        return [_to_dto(row) for row in list_persons(self._db, user_id, limit=limit)]

    def list_kin(self, user_id: str, *, limit: int = 50) -> list[Person]:
        return [_to_dto(row) for row in list_kin_persons(self._db, user_id, limit=limit)]

    def create(
        self,
        user_id: str,
        *,
        display_name: str,
        idempotency_key: str,
        relation: str = "other",
        birth_date=None,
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
    ) -> Person:
        # L1 规则（校验 epistemic / 名字规范化 / 不推断新人 / 六维纯校验）保持单一真源
        row = create_person(
            self._db,
            user_id=user_id,
            display_name=display_name,
            idempotency_key=idempotency_key,
            relation=relation,
            birth_date=birth_date,
            notes=notes,
            source=source,
            epistemic=epistemic,
            kin_term=kin_term,
            preferred_address=preferred_address,
            origin=origin,
            type_label=type_label,
            closeness=closeness,
            closeness_overridden=closeness_overridden,
            generation_delta=generation_delta,
            rank=rank,
            side=side,
            exchange=exchange,
            phase_state=phase_state,
            phase_events=phase_events,
            valid_from=valid_from,
            valid_to=valid_to,
        )
        # B5-03 回填是 L3 业务规则（api/rules/person.py），由端点显式调用。
        return _to_dto(row)

    def soft_delete(self, user_id: str, person_id: str) -> bool:
        return soft_delete_person(self._db, user_id=user_id, person_id=person_id)

    def update(self, user_id: str, person_id: str, *, fields: dict) -> Person:
        row = update_person(self._db, user_id=user_id, person_id=person_id, fields=fields)
        return _to_dto(row)


def get_person_port(db: Session = Depends(get_db)) -> PersonPort:
    """FastAPI dependency provider — binds the request session to the port."""
    return DbPersonAdapter(db)


__all__ = ["DbPersonAdapter", "get_person_port"]
