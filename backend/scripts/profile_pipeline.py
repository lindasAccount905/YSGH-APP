"""管线单条耗时拆解（不做猜测：给每个阶段挂计时器）。

回答的问题：`0.99 秒/条` 里，时间到底花在哪。

被计时的阶段（都在 process_content 的真实调用链上）：
  classify             SetFit 分类
  enrich_place         逆地理补全
  mark_sensitive       敏感标记
  annotate             画像标注
  index_dense          嵌入 dense（一次 RPC）
  index_sparse         嵌入 sparse（另一次 RPC）
  index_total          上面两步 + Qdrant upsert
  total                整条 process_content

用法：
  PYTHONPATH=. .venv/bin/python scripts/profile_pipeline.py [--n 20]
"""
from __future__ import annotations

import argparse
import os
import statistics
import time
from collections import defaultdict

STATS: dict[str, list[float]] = defaultdict(list)


def _wrap(mod, name: str, label: str) -> None:
    orig = getattr(mod, name)

    def timed(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return orig(*args, **kwargs)
        finally:
            STATS[label].append(time.perf_counter() - t0)

    setattr(mod, name, timed)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    a = ap.parse_args()

    from app.core.config import settings
    from app.db.models import Content, User
    from app.infra import embedding
    from app.services import pipeline, pipeline_ext
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    print(f"mock_external_ai={settings.mock_external_ai} "
          f"embedding_service_url={settings.embedding_service_url or '<未配置，走本地>'}")
    print(f"storage_backend={settings.storage_backend}")

    _wrap(pipeline, "_classify_content", "classify")
    _wrap(pipeline, "_index_content", "index_total")
    _wrap(pipeline_ext, "enrich_place_on_ingest", "enrich_place")
    _wrap(pipeline_ext, "mark_sensitive_on_ingest", "mark_sensitive")
    _wrap(pipeline_ext, "annotate_on_ingest", "annotate")
    _wrap(embedding, "encode_dense", "index_dense")
    _wrap(embedding, "encode_sparse", "index_sparse")

    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as db:
        user = db.execute(__import__("sqlalchemy").select(User).limit(1)).scalar_one()
        ids = []
        for i in range(a.n):
            import uuid

            cid = str(uuid.uuid4())
            db.add(Content(id=cid, user_id=user.id, content_type="text",
                           text=f"拆解第 {i} 条：今天下午在小区门口看到一只三花猫，蹲在电动车座上晒太阳。",
                           status="pending", sensitive_status="正常", source="app", extra={}))
            ids.append(cid)
        db.commit()

    # 预热一次（模型/连接池首次开销不算进稳态）
    pipeline.process_content(ids[0])

    per_item = []
    for cid in ids[1:]:
        t0 = time.perf_counter()
        pipeline.process_content(cid)
        per_item.append(time.perf_counter() - t0)

    n = len(per_item)
    total_mean = statistics.mean(per_item)
    print(f"\n样本 {n} 条（已剔除首条预热）")
    print(f"端到端均值 {total_mean*1000:.0f} ms/条  中位 {statistics.median(per_item)*1000:.0f} ms")
    print("\n=== 阶段拆解（占整条的比例按 average 相加估算）===")
    accounted = 0.0
    for label in ("classify", "enrich_place", "mark_sensitive", "annotate",
                  "index_total", "index_dense", "index_sparse"):
        vals = STATS[label]
        if not vals:
            continue
        avg = statistics.mean(vals) * 1000
        # index_dense/sparse 是 index_total 的子项，不计入 accounted
        if label in ("index_dense", "index_sparse"):
            print(f"  {label:<15} {avg:7.1f} ms   （index_total 的子项）")
            continue
        accounted += avg
        print(f"  {label:<15} {avg:7.1f} ms   {avg/(total_mean*1000)*100:4.1f}%")
    other = total_mean * 1000 - accounted
    print(f"  {'其他(DB/事务/框架)':<15} {other:7.1f} ms   {other/(total_mean*1000)*100:4.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
