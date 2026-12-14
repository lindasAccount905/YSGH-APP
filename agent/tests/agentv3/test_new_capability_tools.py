"""#14/#20/#50 新能力工具行为（2026-12-01）。

不联网：用 SimpleNamespace 替身替换 `get_backend_client`，只验证
「字段投影 / 既有上限 / 失败按态说话」这三件模型真正依赖的事。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest


def _invoke(tool, **kwargs):
    return json.loads(tool.invoke(kwargs))


# ── #14 include_text ─────────────────────────────────────────────────────
def test_find_file_include_text_keeps_text_and_passes_flag(monkeypatch) -> None:
    import tools.file_tools as ft

    seen: dict = {}

    def fake_find(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(
            data={
                "status": "ok",
                "items": [
                    {
                        "content_id": "11111111-1111-4111-8111-111111111111",
                        "file_name": "体检报告.pdf",
                        "text": "血压 120/80",
                        "text_chars": 9,
                        "truncated": False,
                        "text_status": "ok",
                    }
                ],
            }
        )

    monkeypatch.setattr(ft, "get_backend_client", lambda: SimpleNamespace(find_file=fake_find))
    out = _invoke(ft.find_file, query="体检报告", include_text=True)
    assert seen["include_text"] is True
    assert out["success"] is True
    assert out["items"][0]["text"] == "血压 120/80"
    assert out["items"][0]["text_status"] == "ok"
    assert out["text_included"] is True
    assert "4000" in out["message"]


def test_find_file_default_drops_text_even_if_backend_leaks_it(monkeypatch) -> None:
    """默认不外发：backend 契约被改写也不能让正文进模型上下文。"""
    import tools.file_tools as ft

    def fake_find(**kwargs):
        assert kwargs.get("include_text") is False
        return SimpleNamespace(
            data={
                "status": "ok",
                "items": [
                    {
                        "content_id": "11111111-1111-4111-8111-111111111111",
                        "file_name": "体检报告.pdf",
                        "text": "不该出现的正文",
                    }
                ],
            }
        )

    monkeypatch.setattr(ft, "get_backend_client", lambda: SimpleNamespace(find_file=fake_find))
    out = _invoke(ft.find_file, query="体检报告")
    assert out["items"][0]["file_name"] == "体检报告.pdf"
    assert "text" not in out["items"][0]
    assert "text_included" not in out


# ── #20 list_recent_events ───────────────────────────────────────────────
def test_list_recent_events_projects_only_location_fields(monkeypatch) -> None:
    import tools.event_tools as et

    def fake_list(days, limit):
        return SimpleNamespace(
            data={
                "days": days,
                "items": [
                    {
                        "event_id": "e-1",
                        "title": "大理旅行",
                        "start_time": "2026-11-02T00:00:00+00:00",
                        "item_count": 12,
                        "status": "confirmed",
                        "text": "不该透传的事件正文",
                    }
                ],
            }
        )

    monkeypatch.setattr(et, "get_backend_client", lambda: SimpleNamespace(list_recent_events=fake_list))
    out = _invoke(et.list_recent_events, days=30, limit=20)
    assert out["success"] is True
    assert out["events"][0]["event_id"] == "e-1"
    assert "text" not in out["events"][0]
    assert out["events"][0]["item_count"] == 12


def test_list_recent_events_empty_is_honest(monkeypatch) -> None:
    import tools.event_tools as et

    monkeypatch.setattr(
        et,
        "get_backend_client",
        lambda: SimpleNamespace(list_recent_events=lambda **_: SimpleNamespace(data={"items": []})),
    )
    out = _invoke(et.list_recent_events, days=7)
    # 2026-12-01 口径修正：空结果 = 调用成功、只是没事件（status=empty, success=True）。
    # 原来断言 success=False，会把"没事件"和"服务坏了"混成一类。
    assert out["status"] == "empty"
    assert out["success"] is True
    # D-003：消息说"是什么状态"，不再用"不要编造"去堵（那句话已收敛到 sp 与 file_tools 一处）
    assert "没有事件" in out["message"]


def test_list_recent_events_clamps_bounds(monkeypatch) -> None:
    import tools.event_tools as et

    seen: dict = {}

    def fake_list(days, limit):
        seen.update(days=days, limit=limit)
        return SimpleNamespace(data={"items": []})

    monkeypatch.setattr(et, "get_backend_client", lambda: SimpleNamespace(list_recent_events=fake_list))
    _invoke(et.list_recent_events, days=9999, limit=9999)
    assert seen == {"days": 365, "limit": 100}


# ── #50 search_favorites ─────────────────────────────────────────────────
def test_search_favorites_projects_and_keeps_sensitive_flag(monkeypatch) -> None:
    import tools.favorite_tools as ft

    def fake_search(query, limit):
        return SimpleNamespace(
            data={
                "items": [
                    {
                        "content_id": "c-1",
                        "content_type": "文章",
                        "favorite_at": "2026-11-20T08:00:00+00:00",
                        "text_snippet": "洱海骑行路线",
                        "sensitive": False,
                        "has_text": True,
                        "raw": "不该透传的整篇正文",
                    },
                    {
                        "content_id": "c-2",
                        "text_snippet": "",
                        "sensitive": True,
                    },
                ]
            }
        )

    monkeypatch.setattr(ft, "get_backend_client", lambda: SimpleNamespace(search_favorites=fake_search))
    out = _invoke(ft.search_favorites, query="洱海")
    assert out["success"] is True
    assert out["favorites"][0]["text_snippet"] == "洱海骑行路线"
    assert "raw" not in out["favorites"][0]
    assert out["favorites"][1]["sensitive"] is True


def test_search_favorites_unavailable_is_not_an_empty_collection(monkeypatch) -> None:
    import tools.favorite_tools as ft
    from clients.backend_client import BackendUnavailable

    def boom(**_):
        raise BackendUnavailable("down")

    monkeypatch.setattr(ft, "get_backend_client", lambda: SimpleNamespace(search_favorites=boom))
    out = _invoke(ft.search_favorites, query="洱海")
    assert out["success"] is False
    assert "暂不可用" in out["message"]


@pytest.mark.parametrize("name", ["find-file", "recall-events"])
def test_new_skills_have_frontmatter_and_bodies(name: str) -> None:
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "src" / "skills" / name / "SKILL.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n") and f"name: {name}" in text
    body = text.split("\n---\n", 1)[1].strip()
    assert len(body) > 200
