"""#20 事件定位端点（2026-12-01）：服务间 agent 能看到"事件"，但只有摘要。

钉死的承诺：
  · `GET /api/v1/events/agent` 只读、挂 `agent_service_user`、不进 OpenAPI；
  · 只回 event_id/标题/开始时间/条数/状态，不回事件正文或成员内容；
  · "最近 N 天"的过滤复用 timeline 的单一 WHERE 真源（含 start_time 非空）。
"""
from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
EVENTS_API = BACKEND_ROOT / "app" / "api" / "events.py"


@pytest.mark.unit
def test_agent_event_route_is_agent_only_and_hidden() -> None:
    tree = ast.parse(EVENTS_API.read_text(encoding="utf-8"))
    fn = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "agent_recent_events"
    )
    dec = fn.decorator_list[0]
    assert isinstance(dec, ast.Call) and dec.args[0].value == "/agent"
    assert dec.func.attr == "get"
    keywords = {kw.arg: kw.value for kw in dec.keywords}
    assert keywords["include_in_schema"].value is False
    defaults = [ast.unparse(d) for d in fn.args.defaults]
    assert any("agent_service_user" in d for d in defaults)
    params = {a.arg for a in fn.args.args}
    assert {"days", "limit"} <= params
    assert "user_id" not in params, "归属只能来自服务间身份，不能接受跨用户参数"


@pytest.mark.unit
def test_since_filter_requires_start_time_in_window() -> None:
    """since 过滤必须排除 start_time 为空的事件，否则草稿会混进"那天"。"""
    import sqlalchemy as sa
    from app.db.models import Event
    from app.services.events.timeline import _timeline_filters

    since = datetime.now(UTC) - timedelta(days=30)
    clauses = _timeline_filters("22222222-2222-4222-8222-222222222222", None, None, False, since)
    sql = str(sa.select(Event).where(*clauses))
    assert "start_time IS NOT NULL" in sql
    assert "start_time >=" in sql
    # 不带 since 时保持改造前的 2 个条件（本人 + 未软删），默认行为不变
    assert len(_timeline_filters("u", None, None, False)) == 2
