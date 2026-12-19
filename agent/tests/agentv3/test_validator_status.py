"""校验未通过的**状态标签**要说真话（2026-12-02）。

事故：20 轮 e2e 里 7 轮 `validator_status=max_rounds`，看日志才发现
`will_retry` 恒为 False、根本没跑第二轮——真实动作是"改写一次仍不合格"。
标签错了，排查就会被带到"轮数不够"上去（真实根因是语言校验误杀文件名）。
"""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

import utils.output_validator as ov


class _FakeAgent:
    """只实现同步运行器用到的 invoke()，不建图、不建库、不触网。"""

    def __init__(self, reply: str) -> None:
        self._reply = reply

    def invoke(self, _payload, _config=None):
        return {
            "messages": [
                HumanMessage(content="我传过一份体检报告，能翻到吗"),
                AIMessage(content=self._reply),
            ]
        }


def test_rewrite_failure_is_not_labelled_max_rounds(monkeypatch):
    monkeypatch.setattr(ov, "_rewrite_reply_only", lambda *a, **k: None)
    result = ov.run_agent_with_validation(
        _FakeAgent("hello 我记下了"), "我传过一份体检报告，能翻到吗", {}, max_rounds=2
    )
    status = result["_diag"]["status"]
    assert status.startswith("rewrite_failed:"), status
    assert "output_shape" in status


def test_language_false_positive_no_longer_blocks_the_turn(monkeypatch):
    """文件名/域名不该再触发重写：这一轮应直接 passed。"""
    called = {"n": 0}

    def _boom(*_a, **_k):
        called["n"] += 1
        return None

    monkeypatch.setattr(ov, "_rewrite_reply_only", _boom)
    result = ov.run_agent_with_validation(
        _FakeAgent("我翻到了体检报告.docx，要我读一下里面的血压那几项吗？"),
        "我传过一份体检报告，能翻到吗",
        {},
        max_rounds=2,
    )
    assert result["_diag"]["status"] == "passed"
    assert called["n"] == 0
