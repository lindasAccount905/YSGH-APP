"""单轮预算与终止条件（H-01）+ 失败四类（H-07）。"""
from __future__ import annotations

import time

import pytest

from agents import run_budget as rb


@pytest.fixture(autouse=True)
def _clean():
    rb.reset()
    yield
    rb.reset()


def _budget(**kw):
    b = rb.RunBudget(**kw)
    return b


def test_wall_clock_stops_further_tool_calls():
    """超过墙钟就不再执行工具，并给出"把话说完"的指令。"""
    b = _budget(deadline_s=0.01)
    time.sleep(0.02)
    reason = b.check("search_memories", {"query": "x"})
    assert reason and "秒" in reason
    # 一旦设了 stop_reason，后续调用一律被拦（不再执行）
    assert b.check("list_persons", {}) == reason


def test_tool_call_cap():
    # reserve_ratio=0：这条专测**硬上限**，收尾预留由 test_reserve_* 覆盖
    # 2026-12-02：名额在 check 时**预占**（record 只记分布），所以这里不再手动 record
    b = _budget(max_tool_calls=2, deadline_s=99, reserve_ratio=0)
    assert b.check("a", 1) == ""
    b.record("a")
    assert b.check("b", 2) == ""
    b.record("b")
    assert "2 次" in b.check("c", 3)


def test_same_signature_repeat_stops_on_third():
    """同名同参：第 3 次不该再执行（结果不会变）。"""
    b = _budget(max_repeat=2, deadline_s=99)
    assert b.check("search_memories", {"q": "大理"}) == ""
    assert b.check("search_memories", {"q": "大理"}) == ""
    third = b.check("search_memories", {"q": "大理"})
    assert third and "同样的参数" in third


def test_different_args_are_not_treated_as_repeat():
    """换关键词继续找是正常行为，不能被当成重复。"""
    b = _budget(max_repeat=2, deadline_s=99)
    for q in ("大理", "云南", "洱海", "双廊"):
        assert b.check("search_memories", {"q": q}) == ""


def test_interleaved_tools_reset_repeat_streak():
    b = _budget(max_repeat=2, deadline_s=99)
    assert b.check("a", 1) == ""
    assert b.check("b", 2) == ""
    # 回到 a，但中间隔了 b —— 连续计数被打断，按新签名算
    assert b.check("a", 1) == ""


def test_distribution_is_reserved_at_check():
    """分布也在 check 时预占：record 不再计数（并行才不会超发）。"""
    b = _budget(deadline_s=99)
    for i, t in enumerate(("search_memories", "search_memories", "save_memory")):
        assert b.check(t, {"i": i}) == ""
        b.record(t)
    assert b.tool_dist == {"search_memories": 2, "save_memory": 1}
    assert b.tool_calls == 3


@pytest.mark.parametrize(
    "text,exc,kind",
    [
        ("HTTP 403 不属于当前用户", "", rb.FAIL_PERMISSION),
        ("CONSENT_REQUIRED", "", rb.FAIL_PERMISSION),
        ("422 参数不合法", "", rb.FAIL_ARG),
        ("missing required field", "", rb.FAIL_ARG),
        ("ReadTimeout timeout", "", rb.FAIL_TRANSIENT),
        ("503 unavailable", "", rb.FAIL_TRANSIENT),
        ("Error: 404 not found", "", rb.FAIL_NOT_FOUND),
        ("收藏 9 不存在", "", rb.FAIL_NOT_FOUND),
        ("409 状态冲突：已存在", "", rb.FAIL_NOT_FOUND),
        ("KeyError 'foo'", "KeyError", rb.FAIL_UNKNOWN),
    ],
)
def test_classify_failure(text, exc, kind):
    assert rb.classify_failure(text, exc) == kind


def test_failure_reply_tells_next_step_not_just_failed():
    """四类话术必须各不相同，且都说清"下一步做什么"。"""
    replies = {k: rb.failure_reply(k, "save_memory") for k in
               (rb.FAIL_ARG, rb.FAIL_TRANSIENT, rb.FAIL_PERMISSION,
                rb.FAIL_NOT_FOUND, rb.FAIL_UNKNOWN)}
    assert len(set(replies.values())) == 5
    assert "改对再试" in replies[rb.FAIL_ARG]
    assert "稍后再试" in replies[rb.FAIL_TRANSIENT]
    assert "设置" in replies[rb.FAIL_PERMISSION]
    assert "别反复试" in replies[rb.FAIL_UNKNOWN]
    # 不得泄露异常原文
    assert "Traceback" not in replies[rb.FAIL_UNKNOWN]


def test_summary_shape():
    b = _budget(deadline_s=99)
    b.check("a", 1)
    b.record("a")
    b.record_failure(rb.FAIL_ARG)
    s = b.summary()
    assert s["tool_calls"] == 1 and s["failures"] == {rb.FAIL_ARG: 1}
    assert s["stopped"] == ""


# ══ 工具计数不能一调用数两遍（2026-12-01 发现的老 bug）═══════════════════

def _msgs():
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    return [
        HumanMessage(content="看看我记过哪些人，顺便看收藏"),
        AIMessage(content="", tool_calls=[
            {"name": "list_persons", "args": {}, "id": "c1"},
            {"name": "get_knowledge_summary", "args": {}, "id": "c2"},
        ]),
        ToolMessage(content="{}", tool_call_id="c1", name="list_persons"),
        ToolMessage(content="{}", tool_call_id="c2", name="get_knowledge_summary"),
        AIMessage(content="好", tool_calls=[{"name": "search_favorites", "args": {}, "id": "c3"}]),
        ToolMessage(content="{}", tool_call_id="c3", name="search_favorites"),
    ]


def test_count_tool_calls_not_doubled():
    from utils.output_validator import _count_tool_messages, tool_call_distribution

    assert _count_tool_messages(_msgs()) == 3
    assert tool_call_distribution(_msgs()) == {
        "list_persons": 1,
        "get_knowledge_summary": 1,
        "search_favorites": 1,
    }


def test_proposed_but_unanswered_still_counted():
    """提议了但没结果（被预算拦下）也要算一次，否则会低估。"""
    from langchain_core.messages import AIMessage, HumanMessage

    from utils.output_validator import _count_tool_messages

    msgs = [HumanMessage(content="x"), AIMessage(content="", tool_calls=[
        {"name": "find_file", "args": {}, "id": "c9"}])]
    assert _count_tool_messages(msgs) == 1


def test_same_tool_total_cap_catches_arg_variation():
    """换参数硬找（签名不同）也要被拦住 —— 这是递归上限被撞的真实原因。
    2026-12-01 实测：模型换 limit/days 反复调同一个工具，signature 全不同，
    单靠"同签名重复"拦不住，最后撞 recursion_limit 整轮报废。
    """
    b = rb.RunBudget(deadline_s=99, max_tool_calls=20, reserve_ratio=0,
                     max_repeat=9, max_per_tool=3, enforce=True)
    for _i, days in enumerate((7, 30, 90)):
        assert b.check("get_recent_memories", {"days": days}) == ""
        b.record("get_recent_memories")
    reason = b.check("get_recent_memories", {"days": 365})
    assert reason and "已经调了 3 次" in reason


def test_parallel_checks_cannot_overshoot_cap():
    """审计反例：上限 2、6 个线程同时 check —— 原来全放行，现在只放 2 个。

    check 与 record 之间不是原子的；把"记账"挪进 check（预占）才守得住。
    """
    import threading

    b = rb.RunBudget(deadline_s=99, max_tool_calls=2, reserve_ratio=0,
                     max_per_tool=9, enforce=True)
    allowed, lock = [], threading.Lock()

    def worker(i):
        r = b.check("search_memories", {"i": i})
        if r == "":
            with lock:
                allowed.append(i)
        b.record("search_memories")

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(allowed) == 2, f"应只放行 2 个，实际 {len(allowed)}"


# ── 第四类上限：token / 成本（2026-12-02） ───────────────────────────


def test_token_cap_stops_next_tool_call():
    """生成 token 到顶就不再开新工具——这是唯一"停得住"的时点（模型刚回来）。

    口径是**输出** token：输入随会话增长（实测末轮已 81k），拿输入设固定上限
    会在长会话里误杀；能失控的是生成与循环。
    """
    b = rb.RunBudget(deadline_s=99, max_tokens=300, reserve_ratio=0, enforce=True)
    b.record_usage(80000, 100, 80100, 0.001)     # 输入很大但输出不多 → 不该拦
    assert b.check("search_memories", {"q": "x"}) == ""
    b.record_usage(90000, 250, 90250, 0.0001)    # 输出累计 350 > 300
    reason = b.check("get_recent_memories", {"days": 7})
    assert reason and "350 token" in reason


def test_cost_cap_uses_gateway_cost_not_a_guess():
    b = rb.RunBudget(deadline_s=99, max_cost_usd=0.01, reserve_ratio=0, enforce=True)
    b.record_usage(100, 50, 150, 0.006)
    assert b.check("save_memory", {}) == ""
    b.record_usage(100, 50, 150, 0.006)          # 累计 0.012 > 0.01
    reason = b.check("list_persons", {})
    assert reason and "0.012" in reason


def test_usage_defaults_and_zero_cost_is_unknown():
    """默认只开生成 token 闸（3000，实测 max 769×4）；成本闸不设数字。

    cost=None 表示"这次没拿到成本"，不能把已知成本稀释成 0。
    """
    b = rb.RunBudget(deadline_s=99)
    assert b.max_tokens == rb.DEFAULT_MAX_TOKENS == 3000
    assert b.max_cost_usd == 0.0
    b.record_usage(10, 5, 15, 0.002)
    b.record_usage(10, 5, 15, None)              # 无成本的一次
    assert b.tokens_total == 30
    assert b.cost_usd == pytest.approx(0.002)
    assert b.cost_known is True


def test_usage_counters_are_thread_safe():
    """模型调用与改写调用可能在不同线程记账，累加不能丢。"""
    import threading

    b = rb.RunBudget(deadline_s=99)
    def worker():
        for _ in range(100):
            b.record_usage(1, 1, 2, 0.000001)

    ts = [threading.Thread(target=worker) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert b.tokens_total == 1600


def test_alternating_signatures_are_caught_as_oscillation():
    """A→B→A→B→A：只看"连续同签名"永远抓不到；窗口计数要能停。"""
    b = rb.RunBudget(deadline_s=99, max_repeat=2, reserve_ratio=0, enforce=True)
    assert b.check("search_memories", {"q": "a"}) == ""
    assert b.check("list_persons", {}) == ""
    assert b.check("search_memories", {"q": "a"}) == ""
    assert b.check("list_persons", {}) == ""
    fifth = b.check("search_memories", {"q": "a"})
    assert fifth and "同样的参数" in fifth


def test_per_tool_reservation_blocks_parallel_overshoot():
    """并行同工具：上限 2、6 个线程同时 check，只能放 2 个。"""
    import threading

    b = rb.RunBudget(deadline_s=99, max_tool_calls=99, max_per_tool=2,
                     reserve_ratio=0, enforce=True)
    allowed, lock = [], threading.Lock()

    def worker(i):
        if b.check("search_memories", {"i": i}) == "":
            with lock:
                allowed.append(i)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(allowed) == 2, f"应只放行 2 个，实际 {len(allowed)}"
