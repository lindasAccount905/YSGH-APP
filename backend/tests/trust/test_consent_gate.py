"""用途授权统一 gate 测试（功能清单第 16 项 · 五项全上线）。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from app.domain.trust.consent_gate import SCOPE_STATUS, GateDecision, evaluate
from app.ports.ports_extra import CONSENT_SCOPES
from fastapi import HTTPException


class FakePort:
    def __init__(self, granted: set[str]):
        self.granted = granted
    def is_granted(self, user_id, scope):
        return scope in self.granted
    def get(self, user_id, scope):
        return "ok" if scope in self.granted else "not_granted"


def test_all_five_scopes_are_declared_and_have_status():
    """五项 scope 全部声明、全部有明确接通状态（不留沉默空白）。"""
    assert set(CONSENT_SCOPES) == set(SCOPE_STATUS)
    assert len(CONSENT_SCOPES) == 5


def test_personalization_is_enforced():
    port = FakePort({"personalization"})
    d = evaluate(port, "u1", "personalization")
    assert d.enforced is True and d.granted is True and d.reason == ""


def test_ungranted_enforced_scope_returns_reason():
    port = FakePort(set())
    d = evaluate(port, "u1", "personalization")
    assert d.enforced is True and d.granted is False
    assert d.reason == "consent_not_granted"


def test_preliminary_scopes_report_honest_not_enforced():
    """无消费方的 scope 诚实报 enforced=False，不假装在管。"""
    port = FakePort({"model_training", "family_share"})
    for scope in ("model_training", "family_share", "support_access", "research_analysis"):
        d = evaluate(port, "u1", scope)
        assert d.enforced is False
        assert d.reason == ""


def test_unknown_scope_is_rejected():
    d = evaluate(FakePort(set()), "u1", "not_a_scope")
    assert d.reason == "unknown_scope" and d.granted is False


# ── #68 回归：personalization 的真实消费点必须经 evaluate（SCOPE_STATUS 才参与判定）──
def _denied(scope: str) -> GateDecision:
    return GateDecision(scope=scope, granted=False, enforced=True, reason="consent_not_granted")


def _granted(scope: str) -> GateDecision:
    return GateDecision(scope=scope, granted=True, enforced=True, reason="")


def test_memory_read_consumes_consent_via_gate(monkeypatch):
    """/memory/agent 的授权判定必须走 evaluate，而不是直读 is_granted。"""
    from app.api import memory as memory_api

    calls: list[tuple[str, str]] = []

    def spy(port, user_id, scope):
        calls.append((user_id, scope))
        return _denied(scope)

    monkeypatch.setattr(memory_api, "evaluate", spy)
    resp = memory_api.get_memory_for_agent(
        db=None, consent=object(), memory=object(), user=SimpleNamespace(id="u1"),
    )
    assert calls == [("u1", "personalization")]
    assert resp.data["status"] == "unavailable"


def test_profile_digest_consumes_consent_via_gate(monkeypatch):
    """/profile/agent/digest 的授权判定必须走 evaluate。"""
    from app.api import agent_profile as ap

    calls: list[tuple[str, str]] = []

    def spy(port, user_id, scope):
        calls.append((user_id, scope))
        return _denied(scope)

    monkeypatch.setattr(ap, "evaluate", spy)
    resp = ap.agent_profile_digest(
        person_id="u1", consent=object(), db=None, user=SimpleNamespace(id="u1"),
    )
    assert calls == [("u1", "personalization")]
    assert resp.data.status == "unavailable"


def test_person_list_consumes_consent_via_gate_and_403s(monkeypatch):
    """#53：未授权的人脉列表走 gate 且显式 403，不再返回 200 空数组。"""
    from app.api import agent_profile as ap

    calls: list[tuple[str, str]] = []

    def spy(port, user_id, scope):
        calls.append((user_id, scope))
        return _denied(scope)

    monkeypatch.setattr(ap, "evaluate", spy)
    with pytest.raises(HTTPException) as excinfo:
        ap.list_persons_for_agent(
            person_id="", limit=50, consent=object(), person_port=object(),
            db=None, user=SimpleNamespace(id="u1"),
        )
    assert calls == [("u1", "personalization")]
    assert excinfo.value.status_code == 403
    assert excinfo.value.detail["code"] == "CONSENT_REQUIRED"


def test_person_list_authorized_empty_stays_200_empty(monkeypatch):
    """#53 对照：已授权但确实没人时仍是 200 + []，agent 侧 suppressed 为空。"""
    from app.api import agent_profile as ap

    class _EmptyPersonPort:
        def list(self, user_id: str, *, limit: int = 50):
            return []

    monkeypatch.setattr(ap, "evaluate", lambda port, uid, scope: _granted(scope))
    resp = ap.list_persons_for_agent(
        person_id="", limit=50, consent=object(), person_port=_EmptyPersonPort(),
        db=None, user=SimpleNamespace(id="u1"),
    )
    assert resp.data == []
