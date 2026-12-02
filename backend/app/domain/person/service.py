"""B5-03 person rules: user-confirmed rows only, soft delete closes content links.

No AI inference and no automatic NER: a person exists only after an explicit user
or import action. The idempotency key is not a new column; the natural key
``(user_id, name_norm)`` is idempotent for the same display name, which is what a
retried create needs.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.person import ContentPerson, Person
from app.domain.person.name_norm import RELATIONS, normalize_name, valid_relation
from app.infra.query_helpers import alive_clause
from app.ports.person_relations import (
    validate_closeness,
    validate_exchange,
    validate_origin,
    validate_phase_events,
    validate_phase_state,
    validate_side,
    validate_type_label,
)

# Backwards-compatible alias for callers that imported the old local helper.
name_norm = normalize_name

Epistemic = Literal["user_confirmed", "imported"]
ALLOWED_EPISTEMIC: frozenset[str] = frozenset({"user_confirmed", "imported"})


class PersonRuleError(ValueError):
    """A request would create an AI-inferred or invalid person."""


def validate_epistemic(epistemic: str) -> Epistemic:
    if epistemic not in ALLOWED_EPISTEMIC:
        raise PersonRuleError(f"epistemic must be user_confirmed|imported, got {epistemic!r}")
    return epistemic  # type: ignore[return-value]


def _validate_six_dimensions(
    *,
    origin: str,
    type_label: list[str],
    closeness: int | None,
    side: str,
    exchange: dict | None,
    phase_state: dict | None,
    phase_events: list[dict],
) -> None:
    """写前调用 T01 纯校验；取值域/上限单一真源在 ports/person_relations。"""
    if not validate_origin(origin):
        raise PersonRuleError(f"invalid origin: {origin!r}")
    if not validate_side(side):
        raise PersonRuleError(f"invalid side: {side!r}")
    if not validate_type_label(type_label):
        raise PersonRuleError("invalid type_label (max 10 non-empty strings)")
    if not validate_closeness(closeness):
        raise PersonRuleError("closeness must be 0..9 or null")
    if not validate_exchange(exchange):
        raise PersonRuleError("invalid exchange (4 axes 0..4, optional constraints)")
    state = phase_state.get("state") if isinstance(phase_state, dict) else None
    if not validate_phase_state(origin, state):
        raise PersonRuleError(f"invalid phase_state {state!r} for origin {origin!r}")
    if not validate_phase_events(phase_events):
        raise PersonRuleError("invalid phase_events (7-value types, max 50, note max 200)")


def create_person(
    db: Session,
    *,
    user_id: str,
    display_name: str,
    idempotency_key: str,
    relation: str = "other",
    birth_date=None,
    notes: str = "",
    source: str = "user",
    epistemic: str = "user_confirmed",
    kin_term: str | None = None,
    preferred_address: str | None = None,
    origin: str = "other_unknown",
    type_label: list[str] | None = None,
    closeness: int | None = None,
    closeness_overridden: bool = False,
    generation_delta: int = 0,
    rank: str | None = None,
    side: str = "na",
    exchange: dict | None = None,
    phase_state: dict | None = None,
    phase_events: list[dict] | None = None,
    valid_from: date | None = None,
    valid_to: date | None = None,
) -> Person:
    """Create or return an existing same-name person; never infer a new one."""
    if not idempotency_key:
        raise PersonRuleError("idempotency_key is required")
    normalized = name_norm(display_name)
    if not normalized:
        raise PersonRuleError("display_name is required")
    validate_epistemic(epistemic)
    normalized_relation = (relation or "other").strip() or "other"
    if not valid_relation(normalized_relation):
        raise PersonRuleError(f"relation must be one of {sorted(RELATIONS)}")
    labels = list(type_label or [])
    events = list(phase_events or [])
    _validate_six_dimensions(
        origin=origin,
        type_label=labels,
        closeness=closeness,
        side=side,
        exchange=exchange,
        phase_state=phase_state,
        phase_events=events,
    )
    existing = db.execute(
        select(Person).where(
            Person.user_id == user_id,
            Person.name_norm == normalized,
            alive_clause(Person),
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    row = Person(
        user_id=user_id,
        display_name=display_name.strip(),
        name_norm=normalized,
        relation=normalized_relation,
        birth_date=birth_date,
        notes=notes or "",
        source=source or "user",
        confidence=1.0,
        epistemic=epistemic,
        kin_term=kin_term,
        preferred_address=preferred_address,
        origin=origin,
        type_label=labels,
        closeness=closeness,
        closeness_overridden=bool(closeness_overridden),
        generation_delta=generation_delta,
        rank=rank,
        side=side,
        exchange=exchange,
        phase_state=phase_state,
        phase_events=events,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    db.add(row)
    db.flush()
    return row


def update_person(
    db: Session,
    *,
    user_id: str,
    person_id: str,
    fields: dict[str, Any],
) -> Person:
    """Partial update of an existing live person.

    Only explicitly supplied fields move. ``display_name`` re-normalizes and
    rejects a collision with another live person; ``phase_events`` appends
    instead of replacing so relationship history survives.
    """
    allowed = {
        "display_name", "relation", "birth_date", "notes", "kin_term", "preferred_address", "origin",
        "type_label", "closeness", "closeness_overridden", "generation_delta",
        "rank", "side", "exchange", "phase_state", "phase_events",
        "valid_from", "valid_to",
    }
    unknown = set(fields) - allowed
    if unknown:
        raise PersonRuleError(f"unknown person update fields: {sorted(unknown)}")
    row = db.execute(
        select(Person).where(
            Person.id == person_id,
            Person.user_id == user_id,
            alive_clause(Person),
        )
    ).scalar_one_or_none()
    if row is None:
        raise PersonRuleError("person_not_found")
    if not fields:
        return row

    new_name = row.display_name
    new_norm = row.name_norm
    if "display_name" in fields:
        new_name = str(fields["display_name"] or "").strip()
        new_norm = name_norm(new_name)
        if not new_norm:
            raise PersonRuleError("display_name is required")
        duplicate = db.execute(
            select(Person).where(
                Person.user_id == user_id,
                Person.name_norm == new_norm,
                Person.id != person_id,
                alive_clause(Person),
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise PersonRuleError("duplicate_name")

    relation = str(fields.get("relation", row.relation) or "").strip() or "other"
    if not valid_relation(relation):
        raise PersonRuleError(f"relation must be one of {sorted(RELATIONS)}")

    origin = str(fields.get("origin", row.origin) or "")
    type_label = (
        list(fields["type_label"] or []) if "type_label" in fields else list(row.type_label or [])
    )
    closeness = fields.get("closeness", row.closeness)
    side = str(fields.get("side", row.side) or "")
    exchange = fields.get("exchange", row.exchange) if "exchange" in fields else row.exchange
    phase_state = fields.get("phase_state", row.phase_state) if "phase_state" in fields else row.phase_state
    phase_events = list(row.phase_events or [])
    if fields.get("phase_events") is not None:
        phase_events.extend(list(fields["phase_events"] or []))

    _validate_six_dimensions(
        origin=origin,
        type_label=type_label,
        closeness=closeness,
        side=side,
        exchange=exchange,
        phase_state=phase_state,
        phase_events=phase_events,
    )

    # All validation passed; now mutate. Keep the order explicit so a future
    # field cannot silently bypass the candidate validation above.
    row.display_name = new_name
    row.name_norm = new_norm
    row.relation = relation
    if "birth_date" in fields:
        row.birth_date = fields["birth_date"]
    if "notes" in fields:
        row.notes = str(fields["notes"] or "")
    if "kin_term" in fields:
        row.kin_term = fields["kin_term"]
    if "preferred_address" in fields:
        row.preferred_address = fields["preferred_address"]
    row.origin = origin
    row.type_label = type_label
    row.closeness = closeness
    if "closeness_overridden" in fields:
        row.closeness_overridden = bool(fields["closeness_overridden"])
    if "generation_delta" in fields:
        row.generation_delta = int(fields["generation_delta"])
    if "rank" in fields:
        row.rank = fields["rank"]
    row.side = side
    row.exchange = exchange
    row.phase_state = phase_state
    row.phase_events = phase_events
    if "valid_from" in fields:
        row.valid_from = fields["valid_from"]
    if "valid_to" in fields:
        row.valid_to = fields["valid_to"]
    row.updated_at = datetime.now(UTC)
    db.flush()
    return row


def list_persons(db: Session, user_id: str, *, limit: int = 50) -> list[Person]:
    return list(
        db.execute(
            select(Person)
            .where(Person.user_id == user_id, alive_clause(Person))
            .order_by(Person.created_at.desc())
            .limit(max(1, min(limit, 100)))
        ).scalars()
    )


def list_kin_persons(db: Session, user_id: str, *, limit: int = 50) -> list[Person]:
    """P-10：称谓投影专用排序。

    近的人先（closeness 0 最近、NULL 最后），同档按最近更新时间倒序；
    与通用 ``list_persons``（按创建时间）分开，避免改坏人物列表的既有顺序。
    """
    return list(
        db.execute(
            select(Person)
            .where(Person.user_id == user_id, alive_clause(Person))
            .order_by(
                Person.closeness.is_(None).asc(),
                Person.closeness.asc(),
                Person.updated_at.desc(),
            )
            .limit(max(1, min(limit, 100)))
        ).scalars()
    )


def soft_delete_person(db: Session, *, user_id: str, person_id: str) -> bool:
    """Soft-delete the person and close every active content relation."""
    row = db.execute(
        select(Person).where(Person.id == person_id, Person.user_id == user_id, alive_clause(Person))
    ).scalar_one_or_none()
    if row is None:
        return False
    now = datetime.now(UTC)
    row.deleted_at = now
    for link in db.execute(
        select(ContentPerson).where(ContentPerson.person_id == person_id, ContentPerson.valid_to.is_(None))
    ).scalars():
        link.valid_to = now
    db.flush()
    return True


__all__ = [
    "ALLOWED_EPISTEMIC",
    "PersonRuleError",
    "create_person",
    "list_kin_persons",
    "list_persons",
    "name_norm",
    "soft_delete_person",
    "validate_epistemic",
]
