"""数据导出测试（卡E03 W3 · 总账 A9 关单：/api/v1/export 恢复）

覆盖（卡面三用例；执行由主控统一跑）：
  - 鉴权 401：无 token 请求
  - 正常导出：满库四类数据（contents/events+成员/corrections/profile）+ attachment 头
  - 空数据：四类空数组 + truncated=False
fixture 风格对齐 conftest.py（client / auth_headers / cleanup_user）+
test_correction.py（pytestmark=integration + SessionLocal 落库）。
注：export router 已在 main.py 注册（卡E03 域内接线），直接用 client 走全链鉴权。
"""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.db.models import Content, CorrectionLog, Event, EventItem, UserProfile
from app.db.session import SessionLocal

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean_buckets():
    """导出限流桶隔离（进程内滑动窗口跨用例清空，避免顺序敏感）"""
    import app.api.export as export_mod

    export_mod._EXPORT_BUCKETS.clear()
    yield
    export_mod._EXPORT_BUCKETS.clear()


def _seed_full(db, user_id: str) -> None:
    """满库：contents(2) / events(1+成员2) / corrections(2) / profile(1)"""
    now = datetime.now(UTC)
    c1 = Content(
        id=str(uuid.uuid4()), user_id=user_id, content_type="text", text="备忘标题",
        taken_at=now - timedelta(hours=1), status="done", source="app",
    )
    c2 = Content(
        id=str(uuid.uuid4()), user_id=user_id, content_type="photo",
        taken_at=now - timedelta(days=1), cos_key=f"photos/{user_id}/a.jpg",
        status="done", source="app",
    )
    db.add_all([c1, c2])
    ev = Event(
        id=str(uuid.uuid4()), user_id=user_id, level=1, title="外出",
        start_time=now - timedelta(days=1), status="confirmed", generated_by="cloud",
    )
    db.add(ev)
    db.flush()
    db.add_all(
        [
            EventItem(event_id=ev.id, content_id=c1.id),
            EventItem(event_id=ev.id, content_id=c2.id),
        ]
    )
    db.add_all(
        [
            CorrectionLog(
                user_id=user_id, content_id=c1.id, old_label="todo",
                new_label="idea", source="active",
            ),
            CorrectionLog(
                user_id=user_id, content_id=None, old_label=None,
                new_label="todo", source="active",
            ),
        ]
    )
    db.add(UserProfile(user_id=user_id, version=1, dimensions={"家庭": ["家人"]}))
    db.commit()


def test_export_requires_auth(client):
    """鉴权 401：无 token 请求 → AUTH_005"""
    r = client.get("/api/v1/export")
    assert r.status_code == 401
    assert r.json()["code"] == "AUTH_005"


def test_export_empty_db(client, auth_headers, cleanup_user):
    """空数据：四类空数组 + truncated=false + 200 + Content-Disposition attachment"""
    user_id, headers = auth_headers("exp-empty")
    db = SessionLocal()
    try:
        r = client.get("/api/v1/export", headers=headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["truncated"] is False
        assert data["contents"] == []
        assert data["events"] == []
        assert data["corrections"] == []
        assert data["profile"]["dimensions"] == {}
        assert data["profile"]["version"] == 0
        # 隐私：user_id_hashed 为 sha256 前缀，不暴露原始 id
        assert data["user_id_hashed"] and data["user_id_hashed"] != user_id
        assert "attachment" in r.headers.get("content-disposition", "")
        assert r.headers["content-type"].startswith("application/json")
    finally:
        cleanup_user(db, user_id)
        db.close()


def test_export_full_db(client, auth_headers, cleanup_user):
    """正常导出：四类字段齐全 + 事件成员 + 图片 url 引用（不含二进制）"""
    user_id, headers = auth_headers("exp-full")
    db = SessionLocal()
    try:
        _seed_full(db, user_id)
        r = client.get("/api/v1/export", headers=headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["truncated"] is False
        assert len(data["contents"]) == 2
        assert len(data["events"]) == 1
        assert len(data["corrections"]) == 2
        assert data["profile"]["dimensions"] == {"家庭": ["家人"]}
        assert data["profile"]["version"] == 1

        ev = data["events"][0]
        assert ev["title"] == "外出"
        assert ev["level"] == 1 and ev["start_time"] is not None
        assert len(ev["item_content_ids"]) == 2

        photo = next(c for c in data["contents"] if c["content_type"] == "photo")
        assert photo["url"] == f"photos/{user_id}/a.jpg"
        assert photo["content_id"]
        text = next(c for c in data["contents"] if c["content_type"] == "text")
        assert text["caption"] == "备忘标题"
    finally:
        cleanup_user(db, user_id)
        db.close()


def test_export_truncated_payload_carries_hint(client, auth_headers, cleanup_user, monkeypatch):
    """#38 回归：截断时必须有可执行的续拉指引（truncated_hint）。

    上限收窄到 1 条、造 2 条内容即可稳定触发 truncated。注意两处常量都要 monkeypatch：
    `_collect_capped` 在**调用期**读 `app.infra.export.EXPORT_MAX_PER_TYPE`（真正砍数据的
    是它），而 hint 文案取 `app.api.export.EXPORT_MAX_PER_TYPE`（api 侧 import 的副本）——
    只改一处会出现"实际砍到 1 条、文案写 2000"的自相矛盾。
    """
    from app.api import export as export_api
    from app.infra import export as export_infra

    monkeypatch.setattr(export_infra, "EXPORT_MAX_PER_TYPE", 1)
    monkeypatch.setattr(export_api, "EXPORT_MAX_PER_TYPE", 1)

    user_id, headers = auth_headers("exp-trunc")
    db = SessionLocal()
    try:
        now = datetime.now(UTC)
        for i in range(2):
            db.add(
                Content(
                    id=str(uuid.uuid4()), user_id=user_id, content_type="text",
                    text=f"第{i}条", taken_at=now, status="done", source="app",
                )
            )
        db.commit()

        r = client.get("/api/v1/export", headers=headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["truncated"] is True
        assert len(data["contents"]) == 1          # 上限生效，确认真的截断了
        assert data["next_cursor"]                 # 续拉凭据必须在
        hint = data["truncated_hint"]
        assert "1 条" in hint                      # 文案里的上限与实际一致
        assert "next_cursor" in hint               # 指引指向可执行动作
    finally:
        cleanup_user(db, user_id)
        db.close()


def test_export_untruncated_payload_has_no_hint(client, auth_headers, cleanup_user):
    """#38 回归：未截断时不得出现 truncated_hint（正常导出的键集合保持旧契约）。"""
    user_id, headers = auth_headers("exp-nohint")
    db = SessionLocal()
    try:
        r = client.get("/api/v1/export", headers=headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["truncated"] is False
        assert data["next_cursor"] in (None, "")
        assert "truncated_hint" not in data
    finally:
        cleanup_user(db, user_id)
        db.close()


def test_profile_export_includes_sensitive_topics():
    """2026-11-25 用户拍板：导出必须含敏感话题（否则用户备份/迁移不完整）。

    这条钉住"导出含敏感项"口径——与注销清除（purge.py）配套但方向相反：
    注销时清除，导出时完整保留，避免用户备份后无法还原敏感设置。
    """
    from types import SimpleNamespace

    from app.infra.export import _profile_out

    class _FakeResult:
        def __init__(self, rows):
            self._rows = rows
        def scalar_one_or_none(self):
            return self._rows[0] if self._rows else None
        def scalars(self):
            outer = self
            class _S:
                def all(self):
                    return outer._rows
            return _S()

    sensitive = SimpleNamespace(
        id=1, topic="老伴离世", disposition="forbid", evidence=["e1"],
        locked=True, added_at=None, updated_at=None,
    )

    class _FakeDB:
        def __init__(self):
            self.calls = 0
        def execute(self, stmt):
            # _profile_out 先查 UserProfile 再查 ProfileSensitive
            self.calls += 1
            if self.calls == 2:
                return _FakeResult([sensitive])
            return _FakeResult([])

    out = _profile_out(_FakeDB(), "u1")
    assert len(out["sensitive"]) == 1
    assert out["sensitive"][0]["topic"] == "老伴离世"
    assert out["sensitive"][0]["disposition"] == "forbid"
