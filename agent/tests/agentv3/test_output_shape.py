"""P-05 回复形态：超长必须由 validator 判出来，并归到可改写类。"""

from __future__ import annotations

from utils.output_validator import OutputValidator, _classify_issues


def test_短回复不报():
    v = OutputValidator()
    assert v._check_reply_shape("今天先这样。") == ""
    assert v._check_reply_shape("") == ""


def test_超字数报过长():
    v = OutputValidator()
    issue = v._check_reply_shape("好" * 801)
    assert "回复过长" in issue
    assert "801" in issue


def test_超句数报过长():
    v = OutputValidator()
    issue = v._check_reply_shape("这是一句话。" * 13)
    assert "回复过长" in issue


def test_长度问题归到可改写类():
    retryable, reason = _classify_issues("回复过长（900 字 / 20 句）：压到 3–5 句以内")
    assert retryable is True
    assert reason == "length"
