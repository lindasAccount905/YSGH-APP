"""P-10：称谓对照只取"关系词 + 名字"都有的行，最多 8 条。"""
from __future__ import annotations

from types import SimpleNamespace

from app.api.chat_dynamic import kin_terms_payload


def _p(kin, name):
    return SimpleNamespace(kin_term=kin, display_name=name)


def test_只保留关系词与名字都非空的行():
    rows = kin_terms_payload([_p("我妈", "王秀兰"), _p("", "李建国"), _p("他爸", "")])
    assert rows == [{"kin_term": "我妈", "display_name": "王秀兰"}]


def test_最多八条且去空白():
    rows = kin_terms_payload([_p(f" 称呼{i} ", f" 名字{i} ") for i in range(12)])
    assert len(rows) == 8
    assert rows[0] == {"kin_term": "称呼0", "display_name": "名字0"}


def test_空输入返回空():
    assert kin_terms_payload([]) == []
    assert kin_terms_payload(None) == []
