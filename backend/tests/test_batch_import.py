"""历史批量入库测试（功能清单第 11 项 · 非第 16 项备份恢复）。

钉住：逐条复用 create_content、单条失败不阻断、幂等计 skipped、聚合只跑一次。
"""

from types import SimpleNamespace
from unittest.mock import patch

from app.api.contents import batch_import_contents
from app.core.errors import ApiError
from app.schemas.content import BatchImportRequest, ContentCreate


def _req(n=3, aggregation=True):
    return BatchImportRequest(
        items=[
            ContentCreate(content_type="text", text=f"记录{i}", client_generated_id=f"cg-{i}")
            for i in range(n)
        ],
        run_aggregation=aggregation,
    )


def _user():
    return SimpleNamespace(id="u1")


def test_batch_reuses_create_content_for_every_item():
    calls = []

    def fake_create(req, db, memory, user):
        calls.append(req.client_generated_id)
        return SimpleNamespace(data={"id": f"c-{req.client_generated_id}"})

    with patch("app.api.contents.create_content", side_effect=fake_create), \
         patch("app.api.contents.find_alive_content_by_cgid", return_value=None), \
         patch("app.services.events.aggregate.aggregate_user", return_value={"status": "ok"}) as agg:
        out = batch_import_contents(_req(), SimpleNamespace(), SimpleNamespace(), _user())

    data = out.data
    assert data.total == 3 and data.created == 3 and data.failed == 0
    assert calls == ["cg-0", "cg-1", "cg-2"]
    assert agg.call_count == 1
    assert agg.call_args.kwargs["mode"] == "full"


def test_one_failure_does_not_block_the_batch():
    def fake_create(req, db, memory, user):
        if req.client_generated_id == "cg-1":
            raise ApiError("CONTENT_003", "内容含敏感信息", http=422)
        return SimpleNamespace(data={"id": f"c-{req.client_generated_id}"})

    with patch("app.api.contents.create_content", side_effect=fake_create), \
         patch("app.api.contents.find_alive_content_by_cgid", return_value=None), \
         patch("app.services.events.aggregate.aggregate_user", return_value={"status": "ok"}):
        out = batch_import_contents(_req(), SimpleNamespace(), SimpleNamespace(), _user())

    data = out.data
    assert data.created == 2 and data.failed == 1
    assert data.items[1].ok is False and "敏感" in data.items[1].error


def test_existing_cgid_counts_as_skipped():
    existing = SimpleNamespace(id="existing-0")

    def fake_create(req, db, memory, user):
        return SimpleNamespace(data={"id": "existing-0" if req.client_generated_id == "cg-0" else "c-new"})

    with patch("app.api.contents.create_content", side_effect=fake_create), \
         patch("app.api.contents.find_alive_content_by_cgid", side_effect=lambda db, uid, cgid: existing if cgid == "cg-0" else None), \
         patch("app.services.events.aggregate.aggregate_user", return_value={"status": "ok"}):
        out = batch_import_contents(_req(2), SimpleNamespace(), SimpleNamespace(), _user())

    assert out.data.skipped == 1 and out.data.created == 1


def test_aggregation_can_be_skipped():
    with patch("app.api.contents.create_content", return_value=SimpleNamespace(data={"id": "c"})), \
         patch("app.api.contents.find_alive_content_by_cgid", return_value=None), \
         patch("app.services.events.aggregate.aggregate_user") as agg:
        out = batch_import_contents(_req(1, aggregation=False), SimpleNamespace(), SimpleNamespace(), _user())
    assert out.data.aggregation is None
    agg.assert_not_called()


def test_aggregation_failure_does_not_negate_import():
    with patch("app.api.contents.create_content", return_value=SimpleNamespace(data={"id": "c"})), \
         patch("app.api.contents.find_alive_content_by_cgid", return_value=None), \
         patch("app.services.events.aggregate.aggregate_user", side_effect=RuntimeError("qdrant down")):
        out = batch_import_contents(_req(1), SimpleNamespace(), SimpleNamespace(), _user())
    assert out.data.created == 1
    assert out.data.aggregation["status"] == "failed"
