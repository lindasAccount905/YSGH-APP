"""Opt in with LINGQU_LIVE=1 and run pytest -m live tests/agentv3/lingqu/test_live.py.

Use LINGQU_DEEPSEEK_API_KEY for direct access. A shared COMPANY_LLM_API_KEY
requires COMPANY_LLM_BASE_URL so probes do not broadcast it to vendor URLs.
Only DeepSeek is required to be online. Report each provider's actual state.
"""

from __future__ import annotations

import os

import pytest

from adapters.lingqu.contracts import HealthState, LLMRequest, ProviderId
from adapters.lingqu.gateway import LingquGateway

_company_key_set = bool(os.getenv("COMPANY_LLM_API_KEY", "").strip())
_deepseek_key_set = bool(os.getenv("LINGQU_DEEPSEEK_API_KEY", "").strip())

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("LINGQU_LIVE") != "1", reason="LINGQU_LIVE!=1"),
    pytest.mark.skipif(not (_company_key_set or _deepseek_key_set), reason="no DeepSeek or gateway key"),
    pytest.mark.skipif(
        _company_key_set and not os.getenv("COMPANY_LLM_BASE_URL", "").strip(),
        reason="shared key requires COMPANY_LLM_BASE_URL for live probes",
    ),
]


def test_live_deepseek_chat():
    gateway = LingquGateway()
    reply = gateway.complete(LLMRequest(system="只回复 OK。", user="回复 OK", max_chars=64, temperature=0.0))
    assert gateway.catalog.get(reply.profile_id).provider is ProviderId.DEEPSEEK
    assert reply.text.strip()
    assert len(reply.text) < 2000


def test_live_all_providers_probe():
    gateway = LingquGateway()
    states = {}
    for profile in gateway.profiles():
        if profile.provider.value in states:
            continue
        states[profile.provider.value] = gateway.probe(profile.id).state
    for provider, state in states.items():
        print(f"{provider}={state.value}")
    assert len(states) == 5
    assert states["deepseek"] is HealthState.OK
