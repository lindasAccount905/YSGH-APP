"""上下文播种：图状态为空时用业务表历史补齐（D-026 末段）。

守卫是本文件的重点——**只在状态为空时播种**。
播种逻辑一旦误判成"总是播种"，模型会看到双份对话，比失忆更糟；
所以这里四条用例就是在钉死这个边界。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from utils.output_validator import _input_messages


@pytest.fixture()
def ctx_with_history():
    from yishu.context import new_context, request_context

    def _set(history):
        ctx = new_context(method="test", user_id="u1", run_id="u1:c1", history=history)
        request_context.set(ctx)
        return ctx

    return _set


def _agent(state_messages=None, raises: bool = False):
    def get_state(_config):
        if raises:
            raise RuntimeError("boom")
        return SimpleNamespace(values={"messages": state_messages or []})

    return SimpleNamespace(get_state=get_state)


CONFIG = {"configurable": {"thread_id": "u1:c1"}}


def test_seeds_when_state_empty(ctx_with_history):
    ctx_with_history(
        [
            {"role": "user", "content": "第一天：我的猫叫豆豆"},
            {"role": "assistant", "content": "记下了，豆豆。"},
        ]
    )
    msgs = _input_messages(_agent(), CONFIG, "第二天：它叫什么")
    assert [m.content for m in msgs] == ["第一天：我的猫叫豆豆", "记下了，豆豆。", "第二天：它叫什么"]
    assert type(msgs[0]).__name__ == "HumanMessage"
    assert type(msgs[1]).__name__ == "AIMessage"


def test_no_seed_when_state_has_messages(ctx_with_history):
    """图里已有历史 → 只送本轮这一句，绝不重复注入。"""
    ctx_with_history([{"role": "user", "content": "旧话"}])
    msgs = _input_messages(_agent([object()]), CONFIG, "这一句")
    assert [m.content for m in msgs] == ["这一句"]


def test_no_history_no_seed(ctx_with_history):
    ctx_with_history([])
    msgs = _input_messages(_agent(), CONFIG, "只有这句")
    assert [m.content for m in msgs] == ["只有这句"]


def test_state_read_failure_means_no_seed(ctx_with_history):
    """读不到状态就不播种：宁可不补，也不能赌一把重复注入。"""
    ctx_with_history([{"role": "user", "content": "旧话"}])
    msgs = _input_messages(_agent(raises=True), CONFIG, "这一句")
    assert [m.content for m in msgs] == ["这一句"]
