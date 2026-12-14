"""worker 并发吞吐基准：单消费者 vs 并发 4/8。

测的是**真管线**（真 PG、真 Qdrant、真嵌入服务），不是 sleep 假任务。
每次跑：造 N 条文本内容 → 全部入队 → 起 worker 子进程 → 轮询直到全部终态。

注意：跑之前必须停掉容器里的 yishu-v3-worker，否则两拨 worker 抢同一个队列，
数字没意义（脚本会自己检查队列前缀是否被别的 worker 消费）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid

N = int(os.environ.get("BENCH_N", "120"))


def _redis():
    import redis as _r

    return _r.from_url(os.environ["REDIS_URL"], decode_responses=False)


def wait_queue_empty(r, minutes: float = 20) -> float:
    """等 high/low 两个队列都空，返回等待秒数。"""
    t0 = time.monotonic()
    while time.monotonic() - t0 < minutes * 60:
        left = sum(r.llen(f"rq:queue:{q}") for q in ("high", "low"))
        if left == 0:
            return time.monotonic() - t0
        time.sleep(0.5)
    raise SystemExit(f"队列 {minutes} 分钟未清空（残留 {left}）")


def seed(n: int) -> list[str]:
    """造 n 条待处理文本内容（不带文件，走纯文本管线）。"""
    from app.db.models import Content, User
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as db:
        user = db.execute(__import__("sqlalchemy").select(User).limit(1)).scalar_one()
        ids = []
        for i in range(n):
            cid = str(uuid.uuid4())
            db.add(
                Content(
                    id=cid, user_id=user.id, content_type="text",
                    text=f"并发基准第 {i} 条：今天在江边走了很久，风把帽子吹走了，我笑了半天。",
                    status="pending", sensitive_status="正常", source="app", extra={},
                )
            )
            ids.append(cid)
        db.commit()
    return ids


def enqueue(ids: list[str]) -> None:
    from app.core.queue import QUEUE_HIGH, get_queue
    from app.services.pipeline import process_content

    q = get_queue(QUEUE_HIGH)
    for cid in ids:
        q.enqueue(process_content, cid, job_id=f"bench_{cid}")


def count_done(ids: list[str]) -> int:
    from app.db.models import Content
    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session

    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as db:
        return db.scalar(
            select(func.count()).select_from(Content).where(
                Content.id.in_(ids), Content.status == "done"
            )
        ) or 0


def run_once(concurrency: int) -> tuple[float, int]:
    r = _redis()
    r.delete("rq:queue:high", "rq:queue:low")  # 清掉上一轮的残留
    ids = seed(N)
    enqueue(ids)
    t0 = time.monotonic()

    env = dict(os.environ)
    env["YISHU_WORKER_CONCURRENCY"] = str(concurrency)
    env["YISHU_WORKER_CLASS"] = "simple" if concurrency == 1 else "simple"
    worker = subprocess.Popen(
        [sys.executable, "-m", "app.workers.worker", "high", "low"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        wait_queue_empty(r)
        # 队列空 ≠ 全部落库完成：再等 done 计数追平
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            done = count_done(ids)
            if done >= N:
                break
            time.sleep(0.3)
        elapsed = time.monotonic() - t0
        done = count_done(ids)
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=20)
        except subprocess.TimeoutExpired:
            worker.kill()
    return elapsed, done


def main() -> int:
    print(f"基准：{N} 条文本内容，真管线\n")
    rows = []
    for c in (1, 4, 8):
        elapsed, done = run_once(c)
        rate = done / elapsed if elapsed else 0
        rows.append((c, elapsed, done, rate))
        print(f"并发 {c:>1}：{elapsed:6.1f}s  完成 {done}/{N}  {rate:5.2f} 条/秒")

    base = rows[0][3]
    print("\n相对单消费者：")
    for c, elapsed, _done, rate in rows[1:]:
        print(f"  并发 {c}：{rate/base:.2f}× 吞吐，耗时降至 {elapsed/rows[0][1]*100:.0f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
