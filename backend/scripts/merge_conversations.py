"""把历史遗留的多段会话并回主会话（单会话模型的一次性迁移）。

背景
----
2026-12-01 之前，`POST /chat/messages` 不带 `conversation_id` 时**一律新建会话**。
结果：同一个用户因为刷新/重装/换设备，被切成了好几段会话。
现在产品模型改成「一个用户，一段会话，从第一天到最后一天都是它」，
但历史数据里那些碎段还在——客户端只认主会话，于是旧内容在界面上"消失"了。

这个脚本不改消息时间、不改内容，只把非主会话的消息 `conversation_id` 改到主会话上，
所以历史接口按 `created_at` 排序出来的顺序天然正确。

关于 agent 的 checkpoint
------------------------
**不改**。每段旧会话在 `memory.checkpoints` 里是独立的 thread（`{user_id}:{conv_id}`），
合并对话表不会把它们并到一起，模型对那几段对话的记忆仍然是缺的。
这是可接受的：新消息从此都进主会话，主会话的 thread 会持续累积；
旧段只影响"更早那些轮"的模型记忆，而它们本来就已不在上下文里。

用法
----
    # 先看会动哪些数据（默认 dry-run，不写库）
    python -m backend.scripts.merge_conversations

    # 真的合并
    python -m backend.scripts.merge_conversations --apply

    # 只处理某个用户
    python -m backend.scripts.merge_conversations --user <uuid> --apply

判定：每个用户的**主会话 = 最早一条消息所属的会话**。与 `_primary_conversation_id` 同一口径，
两边不一致会出现"脚本并到 A、接口写进 B"的分裂。
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict

from app.db.models import ChatMessage
from app.db.session import SessionLocal
from sqlalchemy import func, select, update


def _primary_by_user(db) -> dict[str, str]:
    """每个用户最早一条消息所属会话 → 主会话 id。"""
    rows = db.execute(
        select(ChatMessage.user_id, ChatMessage.conversation_id)
        .order_by(ChatMessage.user_id, ChatMessage.created_at.asc(), ChatMessage.id.asc())
    ).all()
    primary: dict[str, str] = {}
    for user_id, conv_id in rows:
        primary.setdefault(str(user_id), str(conv_id))
    return primary


def _segments(db, user_id: str | None) -> dict[str, dict[str, int]]:
    """{user_id: {conversation_id: 消息数}}"""
    stmt = select(ChatMessage.user_id, ChatMessage.conversation_id, func.count()).group_by(
        ChatMessage.user_id, ChatMessage.conversation_id
    )
    if user_id:
        stmt = stmt.where(ChatMessage.user_id == user_id)
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for uid, conv, n in db.execute(stmt).all():
        out[str(uid)][str(conv)] = int(n)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="把多段会话并回主会话")
    ap.add_argument("--apply", action="store_true", help="真的写库（默认只打印）")
    ap.add_argument("--user", default="", help="只处理这个用户")
    args = ap.parse_args(argv)

    with SessionLocal() as db:
        primary = _primary_by_user(db)
        segs = _segments(db, args.user or None)

        total_users = total_moved = 0
        for uid, convs in sorted(segs.items()):
            if len(convs) <= 1:
                continue
            main_conv = primary.get(uid)
            if not main_conv or main_conv not in convs:
                print(f"! 跳过 {uid}：主会话 {main_conv} 不在统计里（数据异常，人工看）")
                continue
            extras = {c: n for c, n in convs.items() if c != main_conv}
            moved = sum(extras.values())
            total_users += 1
            total_moved += moved
            print(f"\n用户 {uid}")
            print(f"  主会话 {main_conv}  {convs[main_conv]} 条（保留）")
            for c, n in extras.items():
                print(f"  并 入 {c}  {n} 条")
            if args.apply:
                db.execute(
                    update(ChatMessage)
                    .where(ChatMessage.user_id == uid, ChatMessage.conversation_id != main_conv)
                    .values(conversation_id=main_conv)
                )
                db.commit()
                print("  已写库")

    verb = "已合并" if args.apply else "将合并"
    print(f"\n{verb} {total_users} 个用户、{total_moved} 条消息。")
    if not args.apply:
        print("这是 dry-run；加 --apply 才写库。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
