"""B 链工具契约测试（T10–T18 / T23）。

钉住的五条硬判据：

1. **message_id 缺失 → status=rejected**（J2-2/拍板 §32.1），绝不写 backend；
2. 模型无法自报 evidence id（没有该入参），evidence 只来自 ContextVar；
3. ``entry_id`` 形状 ``m_<12hex>``，update/delete 入参是 str（T18）；
4. Recall Kernel 三态 / gap / clarify 原样透传；本地 ilike 降级必带 ``degraded=true``；
5. get_recent/get_stats 同源 read model，service 不可用时显式 unavailable。

替身只打在 ``clients.backend_client`` 的 httpx 层，工具与 client 本体都真实执行。
"""

from __future__ import annotations

import json
import re
import uuid

import pytest
from backend_stub import StubBackendHTTP

import clients.backend_client as bc
from tools import memory_tools as mt
from yishu.context import new_context, request_context

_ENTRY_ID_RE = re.compile(r"^m_[0-9a-f]{12}$")


@pytest.fixture()
def backend(monkeypatch):
    monkeypatch.setenv("AGENT_BACKEND_BASE_URL", "http://127.0.0.1:8010")
    monkeypatch.setenv("AGENT_BACKEND_TOKEN", "test-token")
    # CI 全局把后端检索关掉（AGENT_BACKEND_SEARCH=0）；本文件测的是后端透传，
    # 必须显式打开，否则一律走本地降级（status=unavailable，与用例期望相反）。
    monkeypatch.setenv("AGENT_BACKEND_SEARCH", "1")
    monkeypatch.setenv("AGENT_MIRROR_TO_APP", "0")
    monkeypatch.setattr(bc.httpx, "Client", StubBackendHTTP)
    StubBackendHTTP.reset()
    mt._DEDUP_CACHE.clear()
    yield StubBackendHTTP
    StubBackendHTTP.reset()
    mt._DEDUP_CACHE.clear()


@pytest.fixture()
def ctx():
    def _make(message_id: str | None = "auto"):
        # 显式传 None 表示"backend 没注入锚点"；默认 "auto" 才造一条真实 uuid。
        ctx = new_context(
            method="test",
            user_id="contract-user",
            message_id=str(uuid.uuid4()) if message_id == "auto" else message_id,
        )
        request_context.set(ctx)
        return ctx

    yield _make
    request_context.set(None)


def _invoke(tool, **kwargs) -> dict:
    return json.loads(str(tool.invoke(kwargs)))


def test_message_id_missing_is_rejected_without_any_write(backend, ctx):
    """J2 负向探针：删掉 message_id ⇒ rejected，backend 0 次写入。"""
    ctx(message_id=None)
    result = mt.save_memory.invoke({"content": "没有锚点的记忆"})
    data = json.loads(str(result))
    assert data["status"] == "rejected"
    assert data["reason"] == "missing_message_id"
    assert data["success"] is False
    assert not backend.store
    assert not [c for c in backend.calls if c["method"] == "POST" and c["url"].endswith("/memory/agent")]


def test_llm_cannot_self_report_evidence(backend, ctx):
    """工具签名里根本没有 evidence / message_id 入参 ⇒ 无法自报。"""
    props = mt.save_memory.args_schema.model_json_schema()["properties"]
    assert "evidence" not in props
    assert "message_id" not in props
    c = ctx(message_id=str(uuid.uuid4()))
    result = _invoke(mt.save_memory, content="合法锚点记忆")
    assert result["success"] is True
    write = [c for c in backend.calls if c["method"] == "POST" and c["url"].endswith("/memory/agent")][0]
    assert write["json"]["evidence"] == [{"type": "message_id", "id": c.get("message_id")}]
    assert write["headers"]["X-Agent-Token"] == "test-token"


def test_save_emits_valid_entry_id_and_dual_timestamps(backend, ctx):
    ctx()
    result = _invoke(mt.save_memory, content="双时间契约", topics='["生活"]')
    assert result["success"] is True
    assert _ENTRY_ID_RE.match(result["entry_id"])
    entry = backend.store[result["entry_id"]]
    assert re.fullmatch(r"[0-9a-f-]{10,}", entry["valid_from"])
    assert "T" in entry["recorded_at"]
    assert entry["valid_from"] != entry["recorded_at"]


def test_update_and_delete_take_string_entry_id(backend, ctx):
    """T18：LLM 看到的是 str 入参，schema 里不再是 int。"""
    for tool_name in ("update_memory_summary", "delete_memory"):
        props = getattr(mt, tool_name).args_schema.model_json_schema()["properties"]
        assert "entry_id" in props
        assert "memory_id" not in props
        assert props["entry_id"].get("type") == "string"

    ctx()
    first = _invoke(mt.save_memory, content="修正前：我养了一只猫")
    eid = first["entry_id"]
    upd = _invoke(mt.update_memory_summary, entry_id=eid, summary="用户养猫")
    # T17b：顶层显式 op=update_summary，只发 entry_id/op/summary/operation_id。
    assert upd["success"] is True and upd["entry_id"] == eid and upd["status"] == "updated"
    assert upd["summary"] == "用户养猫" and upd["evidence_reused"] is True
    update_calls = [e for e in backend.calls if e["json"].get("op") == "update_summary"]
    assert len(update_calls) == 1
    assert set(update_calls[0]["json"]) == {"entry_id", "op", "summary", "operation_id"}
    assert backend.store[eid]["summary"] == "用户养猫"
    # 同摘要重试收敛为 idempotent：不是失败，但绝不谎报"刚刚改过"。
    again = _invoke(mt.update_memory_summary, entry_id=eid, summary="用户养猫")
    assert again["success"] is False and again["status"] == "idempotent"
    assert again["changed"] is False and again["idempotent"] is True
    assert "未产生新变更" in again["message"]

    deleted = _invoke(mt.delete_memory, entry_id=eid)
    assert deleted["deleted"] is True and deleted["soft"] is True
    assert deleted["valid_to"] and backend.store[eid]["valid_to"] == deleted["valid_to"]


def test_update_rejects_bad_entry_id_without_writing(backend, ctx):
    ctx()
    bad = _invoke(mt.update_memory_summary, entry_id="1234", summary="摘要")
    assert bad["status"] == "rejected" and bad["reason"] == "invalid_entry_id"
    assert not [c for c in backend.calls if c["method"] == "POST" and c["url"].endswith("/memory/agent")]


def test_update_rejects_foreign_entry(backend, ctx):
    """T17b：backend 200+rejected 不得被工具当成成功。"""
    ctx()
    eid = _invoke(mt.save_memory, content="属于用户甲")["entry_id"]
    # 切到另一个用户上下文，模拟越权更新。
    other = new_context(method="test", user_id="other-user", message_id=str(uuid.uuid4()))
    request_context.set(other)
    result = _invoke(mt.update_memory_summary, entry_id=eid, summary="越权摘要")
    assert result["success"] is False
    assert result["status"] == "rejected"
    assert result["reason"] == "foreign_entry"
    assert result["changed"] is False
    assert "不要声称已更新" in result["message"]
    assert backend.store[eid]["summary"] != "越权摘要"


def test_update_unknown_status_is_not_reported_as_success(backend, ctx, monkeypatch):
    """未知 status 必须 fail-closed，不能当 updated 报给模型。"""

    class _WeirdClient:
        configured = True

        def write_memory(self, _payload):
            return bc.BackendResponse(200, {"status": "mystery", "results": [{}]})

    ctx()
    eid = _invoke(mt.save_memory, content="未知状态码探针")["entry_id"]
    monkeypatch.setattr(mt, "get_backend_client", _WeirdClient)
    result = _invoke(mt.update_memory_summary, entry_id=eid, summary="新摘要")
    assert result["success"] is False
    assert result["status"] == "unavailable"
    assert result["changed"] is False
    assert "未知状态" in result["message"]


def test_search_passthrough_three_states_and_gap(backend, ctx):
    """Recall Kernel 的 status/gap/clarify 不加工成「没有记录」。"""
    ctx()
    _invoke(mt.save_memory, content="去年吃火锅那次")
    backend.search_status = "partial"
    backend.search_gap = ["channel:dense:ConnectionError"]
    out = _invoke(mt.search_memories, query="火锅")
    assert out["status"] == "partial"
    assert out["gap"] == ["channel:dense:ConnectionError"]
    assert out["degraded"] is False
    assert out["memories"][0]["cite_as"] == "S1"
    assert out["memories"][0]["evidence_id"]
    assert out["memories"][0]["snippet"]
    payload = [c for c in backend.calls if c["url"].endswith("/search/agent")][0]["json"]
    assert payload["q"] == "火锅"
    assert len(payload["alternates"]) <= 6
    # 放行后由后端 SearchQuery 默认 enforced 决定，agent 不写死 sensitivity_mode。
    assert "sensitivity_mode" not in payload


def test_search_degradation_is_explicit(backend, ctx, monkeypatch):
    """backend 不可用 ⇒ degraded=true / status=unavailable，不冒充 grounded。"""
    ctx()

    # 直接替换 client 出口（被测工具本体仍真实执行，只在下游注入故障）。
    monkeypatch.setattr(mt, "get_backend_client", _BrokenClient)
    out = _invoke(mt.search_memories, query="香山")
    assert out["degraded"] is True
    assert out["status"] == "unavailable"
    assert out["mode"] == "local_ilike_fallback"
    assert out["gap"] and out["gap"][0].startswith("backend_unavailable")
    assert out["memories"] == []


class _BrokenClient:
    """只提供 configured=True 与必然失败的请求出口。"""

    configured = True

    def search(self, _payload):
        raise bc.BackendUnavailable("timeout", kind="timeout")

    def read_memory(self, limit=None):
        raise bc.BackendUnavailable("timeout", kind="timeout")


def test_recent_and_stats_come_from_read_model(backend, ctx):
    ctx()
    _invoke(mt.save_memory, content="最近三天去香山")
    recent = _invoke(mt.get_recent_memories, days=7, limit=20)
    assert recent["success"] is True
    assert recent["memories"][0]["entry_id"] == recent["memories"][0]["id"]
    stats = _invoke(mt.get_memory_stats)
    assert stats["success"] is True
    assert stats["status"] == "ok"
    assert stats["total_memories"] == 1
    assert stats["total_entries"] == 1


def test_read_unavailable_is_not_fake_empty(backend, ctx, monkeypatch):
    ctx()
    monkeypatch.setattr(mt, "get_backend_client", _BrokenClient)
    recent = _invoke(mt.get_recent_memories, days=7)
    stats = _invoke(mt.get_memory_stats)
    assert recent["status"] == "unavailable" and recent["memories"] == []
    assert stats["status"] == "unavailable" and stats["success"] is False


# ---------------------------------------------------------------------------
# #46 get_recent_memories 的 limit 必须透传到后端（后端可给到 100 条）。
# ---------------------------------------------------------------------------
def test_recent_memories_passes_limit_through_to_backend(backend, ctx):
    ctx()
    _invoke(mt.get_recent_memories, days=7, limit=100)
    reads = [c for c in backend.calls if c["method"] == "GET" and c["url"].endswith("/memory/agent")]
    assert reads, "必须真的读了 read model"
    assert reads[-1]["params"].get("limit") == 100, "limit 不透传，后端仍会按默认条数截断"

    # 越界由工具层夹到 100，不把非法值直接丢给后端。
    _invoke(mt.get_recent_memories, days=7, limit=1000)
    reads = [c for c in backend.calls if c["method"] == "GET" and c["url"].endswith("/memory/agent")]
    assert reads[-1]["params"].get("limit") == 100


# ---------------------------------------------------------------------------
# #61 entry_id 由**完整归一化正文**派生，不再截前 50 字。
# ---------------------------------------------------------------------------
_PREFIX_50 = "今天下午我在小区门口那家开了很多年的老面馆和老板聊了很久，他说现在生意越来越难做，房租也一直在涨呢，"
# 长度为 50 字：正好覆盖旧实现 `_norm(content)[:50]` 的撞车边界。


def test_entry_id_distinguishes_two_items_sharing_first_50_chars():
    """同消息、前 50 字相同但正文不同 ⇒ 必须是两个 entry_id（#61 的核心回归）。"""
    uid, mid = "u1", "mid-1"
    a = mt._entry_id_for(_PREFIX_50 + "，他说生意越来越难做。", uid, mid)
    b = mt._entry_id_for(_PREFIX_50 + "，他提到儿子明年要高考。", uid, mid)
    assert a != b, "前 50 字相同就被算成同一条，第二件会被 backend 幂等吃掉"
    assert _ENTRY_ID_RE.match(a) and _ENTRY_ID_RE.match(b)


def test_entry_id_is_stable_for_retries_of_same_content():
    """同内容重试仍收敛到同一个 entry_id（幂等不能被这次修改破坏）。"""
    uid, mid = "u1", "mid-2"
    content = _PREFIX_50 + "，他说生意越来越难做。"
    # 归一化口径不变：空白差异（换行/空格）视为同一条。
    assert mt._entry_id_for(content, uid, mid) == mt._entry_id_for(
        content.replace("，", "， ").replace("。", "\n。"), uid, mid
    )


def test_two_distinct_items_in_same_message_both_persist(backend, ctx, monkeypatch):
    """端到端：同一条消息里的两件不同事都落库，第二条不再被 entry_id 撞掉。

    前缀近似判重（带 10 分钟窗口）按设计会拦"近似重复"，这里把窗口设为 0
    隔离掉它，只验证 entry_id 不再因前 50 字相同而撞车。
    """
    monkeypatch.setenv("AGENT_DEDUP_WINDOW_MIN", "0")
    ctx(message_id="11111111-2222-3333-4444-555555555555")
    first = _invoke(mt.save_memory, content=_PREFIX_50 + "，他说生意越来越难做。")
    second = _invoke(mt.save_memory, content=_PREFIX_50 + "，他提到儿子明年要高考。")
    assert first["success"] is True and second["success"] is True
    assert first["entry_id"] != second["entry_id"]
    assert len(backend.store) == 2, "同一消息里两件不同的事必须各落一行"


# ---------------------------------------------------------------------------
# #55 纠正旧记忆：save_memory(supersedes=旧id) 一次调用完成写新 + 关旧。
# ---------------------------------------------------------------------------
def test_save_with_supersedes_sends_old_id_in_same_request(backend, ctx):
    ctx()
    old_id = _invoke(mt.save_memory, content="我养了一只猫")["entry_id"]
    result = _invoke(mt.save_memory, content="我养了两只猫，一只橘的一只黑的", supersedes=old_id)
    assert result["success"] is True and result["status"] == "ok"
    assert result["entry_id"] != old_id
    write = [c for c in backend.calls if c["method"] == "POST" and c["url"].endswith("/memory/agent")][-1]
    assert write["json"]["supersedes"] == old_id, "旧 id 必须随同一次写入发给后端（不能拆成两次调用）"


def test_save_with_supersedes_bypasses_near_prefix_dedup(backend, ctx):
    """纠正内容与旧条目写法相近时，不能被前缀近似判重拦成 idempotent。"""
    ctx()
    old_content = _PREFIX_50 + "，他说生意越来越难做。"
    old_id = _invoke(mt.save_memory, content=old_content)["entry_id"]
    new_content = _PREFIX_50 + "，他说其实生意还行。"
    # 前置条件：不带 supersedes 时，这段内容会被判成近似重复。
    assert mt._find_existing_memory(new_content, "contract-user", [{"entry_id": old_id, "text": old_content}])[0]

    result = _invoke(mt.save_memory, content=new_content, supersedes=old_id)
    assert result["success"] is True and result["status"] == "ok"
    assert len(backend.store) == 2


def test_save_with_malformed_supersedes_is_rejected_without_write(backend, ctx):
    ctx()
    result = _invoke(mt.save_memory, content="要纠正的记忆", supersedes="1234")
    assert result["success"] is False
    assert result["status"] == "rejected" and result["reason"] == "invalid_supersedes"
    assert not backend.store, "形状不对的旧 id 不能产生任何写入"
