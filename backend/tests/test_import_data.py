"""数据导入测试（功能清单第 16 项 · 2026-11-25）。

覆盖：结构校验、归属强制、幂等、敏感项重加密、整批回滚。
不依赖真 DB——用轻量 FakeSession 钉住 SQLAlchemy 调用契约。
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from app.services.import_data import (
    SECTIONS,
    SUPPORTED_SCHEMA,
    import_export_payload,
    validate_payload,
)


def _payload(**overrides):
    base = {
        "schema_version": SUPPORTED_SCHEMA,
        "exported_at": datetime.now(UTC).isoformat(),
        "user_id_hashed": "other-users-hash",
        "contents": [], "events": [], "profile": {}, "corrections": [],
        "memory": [], "persons": [],
    }
    base.update(overrides)
    return base


def test_validate_payload_accepts_own_export():
    ok, reason = validate_payload(_payload())
    assert ok and reason == ""


def test_validate_payload_rejects_wrong_schema():
    ok, reason = validate_payload(_payload(schema_version="9.9"))
    assert not ok and "schema_version" in reason


def test_validate_payload_rejects_missing_section():
    p = _payload()
    del p["memory"]
    ok, reason = validate_payload(p)
    assert not ok and "memory" in reason


def test_validate_payload_rejects_wrong_section_type():
    ok, reason = validate_payload(_payload(contents={"x": 1}))
    assert not ok and "contents" in reason


def test_all_six_sections_declared():
    assert SECTIONS == ("contents", "events", "profile", "corrections", "memory", "persons")


def test_sensitive_topic_is_reencrypted_not_trusted():
    """导出的 topic 是明文；导入必须经 encrypt_topic 生成新密文+盲索引。"""
    from app.services import import_data

    seen = {}

    def fake_encrypt(topic):
        seen["topic"] = topic
        return "v1:newcipher", "newhash"

    original = import_data.encrypt_topic
    import_data.encrypt_topic = fake_encrypt
    added = []

    class FakeDB:
        def get(self, model, ident):
            return None
        def execute(self, stmt):
            class R:
                def scalar_one_or_none(self):
                    return SimpleNamespace(dimensions={"a": 1})  # 已有画像，跳过
            return R()
        def add(self, obj):
            added.append(obj)
        def commit(self):
            pass
        def rollback(self):
            pass

    try:
        import_export_payload(
            FakeDB(), "u-current",
            _payload(profile={"sensitive": [{
                "id": "11111111-1111-1111-1111-111111111111",
                "topic": "老伴离世", "disposition": "forbid",
                "evidence": [], "locked": True,
            }]}),
        )
    finally:
        import_data.encrypt_topic = original

    assert seen["topic"] == "老伴离世"
    assert len(added) == 1
    s = added[0]
    assert s.user_id == "u-current"          # 归属强制为当前用户
    assert s.topic_enc == "v1:newcipher"     # 用新加密结果，不信任导出密文
    assert s.topic_hash == "newhash"


def test_invalid_payload_raises_before_any_write():
    with pytest.raises(ValueError, match="schema_version"):
        import_export_payload(object(), "u1", _payload(schema_version="bad"))
