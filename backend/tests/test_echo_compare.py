"""同场景跨年对比测试（B4 · 功能清单第 14 项 A）。

钉住：无配对返回 None、签名 URL 生成、敏感过滤复用、不写 EchoHistory。
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from app.services import echo_compare
from app.services.echo_compare import find_cross_year_pair


def _content(cid, days_ago, ctype="photo", sensitive="正常"):
    taken = datetime.now(UTC) - timedelta(days=days_ago)
    return SimpleNamespace(
        id=cid, user_id="u1", content_type=ctype, taken_at=taken,
        cos_key=f"photos/u1/{cid}.jpg", thumbnail_key=None,
        text="一段回忆", sensitive_status=sensitive, place="杭州",
        deleted_at=None,
    )


def _fake_db(rows=()):
    class R:
        def scalars(self):
            class S:
                def all(self): return list(rows)
            return S()
    return SimpleNamespace(
        get=lambda *_a, **_k: None,
        execute=lambda *_a, **_k: R(),
    )


def test_no_past_candidate_returns_none():
    db = _fake_db()
    with patch.object(echo_compare, "_select_candidate", return_value=None):
        assert find_cross_year_pair(db, "u1") is None


def test_past_must_be_photo_with_media():
    past = _content("p1", 365)
    past.content_type = "text"
    db = _fake_db()
    with patch.object(echo_compare, "_select_candidate", return_value=(past, "fp", "text")):
        assert find_cross_year_pair(db, "u1") is None


def test_pair_returns_signed_urls_and_no_fabrication():
    past = _content("p1", 365)
    current = _content("c1", 0)

    class R:
        def __init__(self, rows): self._rows = rows
        def scalars(self):
            o = self
            class S:
                def all(self): return o._rows
            return S()

    db = _fake_db([current])
    with patch.object(echo_compare, "_select_candidate", return_value=(past, "fp", "去年今日的文字")), \
         patch.object(echo_compare, "_screen_text", side_effect=lambda t: t):
        result = find_cross_year_pair(db, "u1")

    assert result is not None
    assert result["past"]["content_id"] == "p1"
    assert result["current"]["content_id"] == "c1"
    assert result["past"]["photo_url"].startswith("/api/v1/media/")
    assert result["current"]["photo_url"].startswith("/api/v1/media/")
    assert "exp=" in result["past"]["photo_url"]


def test_sensitive_current_is_skipped():
    past = _content("p1", 365)
    bad = _content("c1", 0, sensitive="敏感")

    class R:
        def scalars(self):
            class S:
                def all(self): return [bad]
            return S()
    db = _fake_db([bad])
    with patch.object(echo_compare, "_select_candidate", return_value=(past, "fp", "text")), \
         patch.object(echo_compare, "_screen_text", side_effect=lambda t: t):
        assert find_cross_year_pair(db, "u1") is None


def test_llm_reject_current_yields_none():
    past = _content("p1", 365)
    current = _content("c1", 0)

    class R:
        def scalars(self):
            class S:
                def all(self): return [current]
            return S()
    db = _fake_db([current])
    with patch.object(echo_compare, "_select_candidate", return_value=(past, "fp", "text")), \
         patch.object(echo_compare, "_screen_text", return_value=None):
        assert find_cross_year_pair(db, "u1") is None
