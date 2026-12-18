"""PersonPort L2 contract test + 3 negative probes (design §3.4 rule 4).

Domain/person owns the rules (epistemic whitelist, name normalization, never
infer a new person); the adapter only binds the session and maps ORM→DTO.
The §3.2 cursor pagination was fiction (real query is limit-only) — removed.
"""
from __future__ import annotations

import uuid
from datetime import date

import pytest
from app.infra.person import DbPersonAdapter, get_person_port
from app.ports.person import Person, PersonPort

pytestmark = pytest.mark.integration


def test_adapter_implements_contract(db_user):
    db, _ = db_user
    assert isinstance(get_person_port(db), PersonPort)


def test_create_get_list_dto(db_user):
    db, user = db_user
    uid = str(user.id)
    port = DbPersonAdapter(db)
    created = port.create(
        uid, display_name="测试人物", idempotency_key=f"contract-{uuid.uuid4().hex[:8]}",
    )
    assert isinstance(created, Person)
    assert isinstance(created.person_id, str)  # DTO 用 str，不是 ORM 的 UUID 列
    assert port.get(uid, created.person_id) is not None
    assert any(p.person_id == created.person_id for p in port.list(uid))
    db.commit()


def test_kin_prompt_prefers_closer_person_with_same_kin_term(db_user):
    from app.api.chat_dynamic import kin_terms_for

    db, user = db_user
    uid = str(user.id)
    port = get_person_port(db)
    for name, address, distance in [("近亲", "小姨", 1), ("远亲", "大姨", 3)]:
        port.create(
            uid, display_name=name, kin_term="姨", preferred_address=address, closeness=distance,
            idempotency_key=f"kin-{uuid.uuid4().hex[:8]}",
        )
    assert [row.display_name for row in port.list_kin(uid, limit=1)] == ["近亲"]
    assert kin_terms_for(db, uid) == [{"kin_term": "姨", "display_name": "近亲", "preferred_address": "小姨"}]


def test_create_keeps_birth_date(db_user):
    """回归钉子：L3 传 birth_date，契约/adapter 必须接受并持久化（漏传=500）。"""
    db, user = db_user
    uid = str(user.id)
    birthday = date(1990, 5, 20)
    created = DbPersonAdapter(db).create(
        uid,
        display_name="带生日的人",
        idempotency_key=f"birthday-{uuid.uuid4().hex[:8]}",
        birth_date=birthday,
    )
    db.commit()
    assert DbPersonAdapter(db).get(uid, created.person_id).birth_date == birthday


# ---- 3 negative probes -------------------------------------------------- #
def test_negative_epistemic_rejected(db_user):
    """负向探针1：AI 推断的 epistemic 被拒（B5-03 禁止凭空建人）。"""
    from app.domain.person import PersonRuleError

    db, user = db_user
    port = DbPersonAdapter(db)
    with pytest.raises(PersonRuleError):
        port.create(
            str(user.id), display_name="AI 编的", idempotency_key="bad-epistemic",
            epistemic="ai_inferred",
        )


def test_negative_cross_user_get(db_user, make_user):
    """负向探针2：A 查不到 B 的 person（用户隔离）。"""
    db, user = db_user
    other = make_user(db, "person-contract-other")
    try:
        uid, oid = str(user.id), str(other.id)
        p = DbPersonAdapter(db).create(uid, display_name="我的家人", idempotency_key="cross-user")
        db.commit()
        assert DbPersonAdapter(db).get(oid, p.person_id) is None
    finally:
        db.delete(other)
        db.commit()


def test_negative_soft_delete_idempotent(db_user):
    """负向探针3：重复软删返回 False，不报错（幂等）。"""
    db, user = db_user
    uid = str(user.id)
    port = DbPersonAdapter(db)
    p = port.create(uid, display_name="要删的人", idempotency_key="del-contract")
    db.commit()
    assert port.soft_delete(uid, p.person_id) is True
    db.commit()
    assert port.soft_delete(uid, p.person_id) is False
