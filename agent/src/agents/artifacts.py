"""大工具结果落库（任务书 03 · H-08）。

为什么
------
工具回执占上下文约 96%（实测中位 455 字、最大 2856 字）。全部留在历史里，
等于每轮都在搬旧账，又慢又贵。

做法
----
**只压"读类工具"的大结果**，而且**不新增回捞工具**：
标记里直接告诉模型"需要原文就重新调用一次（参数相同）"——
读类工具是幂等的，重跑一次就是天然的回捞路径。
这样既不增加第 19 个工具（每个工具都要吃几百字 schema），
也不会出现"压掉了却拿不回来"。

写类工具（save_memory 等）的结果本来就短，不动。

存放位置
--------
`AGENT_ARTIFACT_DIR`，默认 `/data/artifacts`（容器里是持久 bind mount）。
落盘是为了审计与排障：上下文里省了，服务端还留着原文。
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

#: 超过这个长度才留档。实测工具返回：中位 455 字、均值 697、最大 2856。
#: 取 800 ≈ 中位以上一段——**只影响留档多少，不影响上下文**（当前轮不截断）。
DEFAULT_MAX_INLINE_CHARS = 800

#: 读类工具：结果可重新获取，压掉安全。
READ_TOOLS = frozenset({
    "search_memories", "get_recent_memories", "get_memory_stats",
    "search_knowledge_collections", "get_knowledge_summary", "search_favorites",
    "list_recent_events", "list_persons", "find_file", "fetch_url_content",
    "export_knowledge_collections",
})


def _max_inline() -> int:
    try:
        return int(os.getenv("AGENT_TOOL_RESULT_MAX_CHARS", str(DEFAULT_MAX_INLINE_CHARS)))
    except (TypeError, ValueError):
        return DEFAULT_MAX_INLINE_CHARS


def enabled() -> bool:
    """是否开启留档。**默认关闭**。

    2026-12-01 判定：留档写的是工具返回原文，可能含用户隐私（病情、住址、第三人）。
    sp 的隐私纪律是"默认不存"，所以这里必须 opt-in，而不是默认开。
    需要排障时设 `AGENT_ARTIFACT_DIR` 再开。
    """
    return bool((os.getenv("AGENT_ARTIFACT_DIR") or "").strip())


def _dir() -> Path:
    p = Path(os.getenv("AGENT_ARTIFACT_DIR") or "/tmp/yishu-artifacts")
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:  # 容器外/只读环境：退回临时目录，仍然能跑
        p = Path("/tmp/yishu-artifacts")
        p.mkdir(parents=True, exist_ok=True)
    return p


def maybe_offload(tool: str, text: str) -> tuple[str, str]:
    """给大结果留一份服务端副本，返回 (给模型看的文本, artifact_id)。

    **当前轮不截断**——这是 2026-12-01 实测改的：
    第一版把超长结果换成"摘要 + 需要就再调一次"，结果模型真的去再调，
    再调又被截断，死循环撞 `recursion_limit`，那一轮回复直接报废
    （日志 `validator_status=recursion_salvaged`）。
    截断必须按**历史**粒度做（只压上一轮以前的结果），不能压当前轮——
    当前轮的结果模型正要拿去回答。

    所以这里只做两件事：留档（审计/排障）+ 返回 artifact_id。
    文本原样返回，调用方不得替换。
    """
    limit = _max_inline()
    if not enabled() or tool not in READ_TOOLS or len(text) <= limit:
        return text, ""

    aid = hashlib.sha1(f"{tool}|{text[:200]}|{time.time()}".encode("utf-8", "ignore")).hexdigest()[:12]
    try:
        import json

        (_dir() / f"{aid}.json").write_text(
            json.dumps({"tool": tool, "chars": len(text), "body": text}, ensure_ascii=False),
            encoding="utf-8",
        )
        try:
            (_dir() / f"{aid}.json").chmod(0o600)   # 只本人可读：里面是用户原文
        except OSError:
            pass
        _prune()
    except OSError:
        return text, ""

    return text, aid


#: 保留多少个 artifact。
#: 实测单个 artifact 均值 **2,459 字节**（22 个样本合计 54 KB）。
#: 200 个 ≈ 480 KB，对任何磁盘都可忽略；按"20 轮/天 × 7 天"留一周多的余量。
#: 注：早先我写过"不设上限一个月能写满盘"——**那是没算的胡话**：
#: 即使一天 100 轮、每轮 1 个大结果，一个月也只有 ~7 MB。
#: 也不该拿开发机的剩余空间当生产环境来论证（本机是开发机，存储形态未验证）。
#: 设上限的意义是"不无限堆"，不是"防写满"。
MAX_KEEP = 200
_WRITE_COUNT = 0


def _prune() -> None:
    """每写 5 个清理一次：只留最新 MAX_KEEP 个。

    间隔不能太大：每 25 个清一次时，清理后的尾巴会再堆 25 个，
    实测 30 次写入会留下 10 个（超过 MAX_KEEP=5）。间隔 5 ⇒ 超出上界恒定 ≤5。
    """
    global _WRITE_COUNT
    _WRITE_COUNT += 1
    if _WRITE_COUNT % 5:
        return
    try:
        files = sorted(_dir().glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        for old in files[MAX_KEEP:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass
