"""
忆光 - 记忆管理工具
提供记忆的存储、搜索、分类等功能
"""

import hashlib
import json
import logging
import os
import re
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from langchain.tools import tool

from clients.backend_client import BackendError, BackendUnavailable, get_backend_client
from tools.tag_rules import coerce_str_list, validate_collection_tags, validate_memory_tags
from yishu import degradation
from yishu.context import new_context, request_context
from yishu.db_errors import APIError

logger = logging.getLogger(__name__)

# ── 判重口径（与 utils/output_validator._check_duplicate_tool_calls 对齐）──
# LLM 反复调 save_memory 时，**每次的 content 往往不是逐字相同**：实测尾部常被
# 追加时间/语气词（如"（10月5日）""，我记下来了。"），于是
#   · 逐字相等去重 → 永不命中 → 每次真写库 → 模型以为没存成功 → 继续调
#     → LangGraph 递归上限耗尽（GraphRecursionError，实测 12s 后炸）
#   · 而 validator 按 `content[:50]` 判重 → 判为 terminal，但那是**事后**判定，
#     循环已经发生、垃圾记忆已经写入、延迟已经付出去了。
# 结论：判重必须做在**工具层**（唯一能事中终止循环的位置），且前缀长度须与
# validator 同口径，否则两层各判各的，永远对不上。
#
# ⚠️ 该常量现在**只剩一个用途**：截断 `_common_prefix_len` 的比较范围（前缀近似
# 判重的性能上限）。entry_id 已改为完整正文哈希（#61），不再引用它——不要再把
# 它接回 entry_id，否则同一消息里开头雷同的两件事会撞成一条。
DEDUP_PREFIX_LEN = 50
# 前缀过短（如"今天"两个字）时做近似去重会误伤真实的不同记忆，低于此长度不启用。
DEDUP_MIN_PREFIX = 12
# 公共前缀阈值：尾部仅差日期/标点时（"…红叶特别美（10月5日）" vs "…红叶特别美（10月6日）"）
# 双向 startswith 都不成立，用公共前缀兜住。
NEAR_PREFIX_LEN = 20
# 窗口内最多回看多少条做比较（同一用户 10 分钟内不可能攒出上百条）
DEDUP_SCAN_LIMIT = 50

# 进程内判重缓存：只用于**事中终止 LLM 重复调用**，不承担跨进程幂等
# （跨进程幂等由 backend 的 entry_id / batch_hash 负责，见 clients/backend_client.py）。
# key=user_id，value=[(entry_id, 归一化正文, 时间戳)]；窗口与本地预检一致。
_DEDUP_CACHE: dict[str, list[tuple[str, str, float]]] = {}
_DEDUP_CACHE_MAX = DEDUP_SCAN_LIMIT * 2


def _get_client():
    """收藏与抓取工具专用的旧表客户端。

    ⚠️ 6 个记忆工具**不得**调用本函数（WBS T10/T14）：记忆读写只走
    ``clients.backend_client`` 的 HTTP 契约。这里保留它是因为 12 工具中另 5 个
    收藏工具 + 1 个抓取工具仍在使用旧表，且本轮明确不动它们（拍板：数量与名字恒定）。
    """
    from storage.database.supabase_client import get_supabase_client

    request_context.get() or new_context(method="memory_tool")
    return get_supabase_client()


def _get_user_id() -> str:
    """从请求上下文取当前 user_id（**fail-closed**，2026-10-04）。

    原实现：`return os.getenv("COZE_USER_ID", "default")` —— 上下文缺失时
    回落到一个**全局共享**的 user_id。后果不是「拿不到数据」，而是
    **所有用户的数据混进同一个身份**：
      · `save_memory` 写进公共桶；
      · `search_memories` / `get_recent_memories` /
        `export_knowledge_collections` 等 13 处 `.eq("user_id", ...)`
        全部作用在公共桶上 ⇒ **跨用户串档**。
      · 更隐蔽的是它**不报错**：没有用户维度的审计日志，静默就是常态。

    现在缺失即抛错拒绝执行。`yishu/context.current_user_id` 早已是同样口径
    （其 docstring 明确写了「不读环境变量冒充用户」），但本文件仍在用旧写法，
    同一仓库自相矛盾——统一到 fail-closed。
    """
    ctx = request_context.get()
    if ctx and ctx.user_id:
        return ctx.user_id
    from yishu.observability import log_audit

    log_audit("user_id_missing_reject", tool="memory_tools")
    raise PermissionError("缺少 user_id，拒绝执行记忆操作（防止跨用户串档）")


def _dedup_window_minutes() -> int:
    """前缀近似去重的时间窗（分钟）。设 0 可关闭第二级去重。"""
    try:
        return max(0, int(os.getenv("AGENT_DEDUP_WINDOW_MIN", "10")))
    except (TypeError, ValueError):
        return 10


def _norm(text: str) -> str:
    """归一化判重文本：去所有空白（LLM 重试的差异常是换行/空格这类排版噪声）。"""
    return re.sub(r"\s+", "", text or "")


def _common_prefix_len(a: str, b: str) -> int:
    """公共前缀长度（只比较前 `DEDUP_PREFIX_LEN` 字：更长的相同前缀对"近似重复"
    的判定没有增量信息，截断只为控制比较成本；不代表超出部分不同就不算重复）。"""
    limit = min(len(a), len(b), DEDUP_PREFIX_LEN)
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


def _find_existing_memory(
    content: str,
    user_id: str,
    entries: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str]:
    """两级判重**本地预检**：先逐字相等，再「时间窗内 + 前缀近似」。

    返回 `(entry_id, match_kind)`；未命中时 `(None, "")`。match_kind 取
    `exact` / `prefix` / `near`，供日志区分是哪一级拦下的。

    WBS T11 后的口径变化：候选来自 backend ``GET /memory/agent`` 的 read model
    （``entries``）与**本进程**成功写入缓存，**不再直连旧 ``memories`` 表**。
    这里的判重只是"事中终止 LLM 循环"的预检；跨进程幂等由 backend 按
    ``entry_id`` / ``batch_hash`` 完成，agent 侧不再做 DB 唯一索引冲突处理。

    判定三级（`min_len` 均为两者的较短长度）：
      · `prefix` —— 一方是另一方的前缀（覆盖"尾部追加"与"截短"两个方向）
      · `near`  —— 公共前缀 ≥ `NEAR_PREFIX_LEN`（覆盖"尾部只差一个日期/标点"）
      · 都不满足 ⇒ 视为不同内容，正常写入

    ⚠️ 近似去重的固有取舍：窗口内提交两条开头相同的长记忆会被判为重复。
    用时间窗（默认 10 分钟）把误伤面压到"同一次交互内的重复提交"这一现实场景；
    真要关掉设 ``AGENT_DEDUP_WINDOW_MIN=0``。
    """
    new_norm = _norm(content)
    window = _dedup_window_minutes()
    # 候选：backend read model 的正文 + 本进程最近成功写入（后者保证 LLM
    # 在 backend 快照尚未刷新时也能被事中拦下）。
    candidates: list[tuple[str, str]] = []
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("entry_id") or "")
        if eid:
            candidates.append((eid, str(item.get("text") or item.get("content") or "")))
    for eid, old_norm, ts in list(_DEDUP_CACHE.get(user_id, [])):
        if window <= 0 or time.time() - ts <= window * 60:
            candidates.append((eid, old_norm))

    rows_in_window = len(candidates)
    for eid, old_raw in candidates:
        old_norm = _norm(old_raw)
        if not old_norm:
            continue
        if old_norm == new_norm:
            return eid, "exact"
        min_len = min(len(old_norm), len(new_norm))
        if window <= 0 or min_len < DEDUP_MIN_PREFIX:
            continue
        if old_norm.startswith(new_norm) or new_norm.startswith(old_norm):
            return eid, "prefix"
        if _common_prefix_len(old_norm, new_norm) >= NEAR_PREFIX_LEN:
            return eid, "near"

    # 只记长度与候选数，**不记内容**（隐私纪律同 observability 模块）。
    from yishu.observability import log_event

    log_event(
        "save_memory_dedup_miss",
        level=logging.DEBUG,
        content_len=len(content),
        window_min=window,
        rows_in_window=rows_in_window,
    )
    return None, ""


def _remember_for_dedup(user_id: str, entry_id: str, content: str) -> None:
    """把一次成功写入记进进程内判重缓存（只存归一化正文，不存原文）。"""
    bucket = _DEDUP_CACHE.setdefault(user_id, [])
    bucket.append((entry_id, _norm(content), time.time()))
    del bucket[:-_DEDUP_CACHE_MAX]


def _entry_id_for(content: str, user_id: str, message_id: str) -> str:
    """生成 ``m_<12hex>``：由**真实 message_id** + **完整归一化正文**派生。

    为什么用完整正文而不是前 50 字（#61）：同一轮对话里模型可能并行发起两次
    save（两件不同的事），它们的 message_id 相同；若只哈希前 50 字，正文开头
    雷同的两条会算出同一个 entry_id，后端按 entry_id 幂等 ⇒ 第二条被静默吃掉。
    用完整正文哈希后：同内容重试仍收敛到同一个 entry_id（后端幂等不变），
    同一消息里正文不同的两条则各得一个 id，互不覆盖。

    近似重复（尾部只差日期/标点）不靠这里兜，靠 ``_find_existing_memory`` 的
    前缀判重（``DEDUP_MIN_PREFIX`` / ``NEAR_PREFIX_LEN`` / 时间窗）。
    """
    digest = hashlib.sha256(f"{user_id}|{message_id}|{_norm(content)}".encode()).hexdigest()[:12]
    return f"m_{digest}"


def _message_id() -> str:
    """backend 注入的真实消息锚点（拍板 §32.1）。

    ``request_context.get()?.get("message_id")`` 是唯一来源；**绝不**接受模型自报
    id，也没有任何环境变量兜底。缺失时抛 ``PermissionError``，由工具层转成
    ``status="rejected"``（200 回执），不产生任何 backend 写入。
    """
    ctx = request_context.get()
    raw = ctx.get("message_id") if ctx is not None else None
    value = str(raw or "").strip()
    if not value:
        raise PermissionError("缺少 message_id evidence 锚点，拒绝写入")
    return value


def _entry_id_valid(entry_id: str) -> bool:
    """与 backend ``_ENTRY_ID_RE`` 同口径的本地形状预检。"""
    return bool(re.fullmatch(r"m_[0-9a-f]{12}", str(entry_id or "")))


def _iso_now() -> tuple[str, str]:
    """返回 ``(valid_from=YYYY-MM-DD, recorded_at=ISO8601)``（双时间不合并）。"""
    now = datetime.now(UTC)
    return now.date().isoformat(), now.isoformat()


def _parse_content(content: Any) -> str:
    """安全地将content转换为字符串"""
    if isinstance(content, str):
        return content
    elif isinstance(content, list):
        if content and isinstance(content[0], str):
            return " ".join(content)
        else:
            return " ".join(
                item.get("text", "") for item in content if isinstance(item, dict) and item.get("type") == "text"
            )
    return str(content)


def _related_from_entries(
    entries: list[dict[str, Any]],
    exclude_id: str,
    *,
    topics: list[str] | None = None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """从 backend read model 的 ``entries`` 里挑相关记忆（不再查旧表）。

    canonical 行没有 V3 的 mood/topics/category 列，故按**正文关键词重合**选：
    先用调用方给出的主题词，不足则用公共汉字片段兜底。只做展示增强，拿不到
    就返回空列表，**绝不**因此让主写入失败（历史坑：联想失败曾放大成 32s 循环）。
    """
    if not entries:
        return []
    topic_set = {str(t).strip() for t in (topics or []) if str(t).strip()}
    scored: list[tuple[int, dict[str, Any]]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("entry_id") or "")
        if not eid or eid == exclude_id:
            continue
        text = str(item.get("text") or "")
        overlap = sum(1 for t in topic_set if t and t in text)
        if not overlap and topics:
            continue
        scored.append(
            (
                overlap,
                {
                    "id": eid,
                    "entry_id": eid,
                    "content": text,
                    "summary": item.get("summary") or "",
                    "created_at": item.get("valid_from") or item.get("recorded_at"),
                },
            )
        )
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("created_at") or "")), reverse=False)
    return [_jsonable(item) for _, item in scored[: max(0, min(limit, 3))]]


def _note_degrade(reason: str, *, first_level: int = logging.WARNING, **fields: Any) -> None:
    """记一次增强路径降级：**计数 + 日志**（首次 `first_level`，之后 INFO）。

    **为什么需要它（台账 §7.12）**：早先实现对降级的处置是"只记一条 INFO 日志"
    甚至**裸 `return`**，于是用户侧的形态是「AI 说已记住、卡片也出了，但 App 时间轴 /
    检索一片空白」，而**没有任何人被告知**。这里做两件事：

      ① 计数（进 `yishu.degradation`，由 `/health` 的 `degradation` 字段暴露）；
      ② 打日志——**首次用 `first_level`**（运维在启动或首次发生时必定看见），之后降为
         INFO 防止每轮对话刷屏。旧代码写"别刷 WARNING"的顾虑，用"只刷一次"满足，
         而不是"永不告警"。
    """
    first = degradation.note(reason)
    from yishu.observability import log_event

    log_event(f"degrade_{reason}", level=first_level if first else logging.INFO, **fields)


def _mirror_memory_to_app(
    memory_id: Any,
    content: str,
    *,
    mood: str | None,
    topics: list[str] | None,
    people: list[str] | None,
    location: str | None,
    category: str | None,
) -> None:
    """把 agent 记忆**镜像**成 App 的正式 contents（W1 记忆域打通）。

    ## 为什么必须镜像（否则 Agent 的记忆是假的）

    AI 页保存的记忆此前只进 agent 自己的 `memories` 表，App 的时间轴/检索/回响
    完全看不见——用户对 Agent 说「记一下我今天去了香山」，换到 App 里**什么都没有**。
    这正是功能对齐计划 W1 的核心缺口，也触碰项目铁律「假状态比错误更贵」。

    ## 镜像后的效果

    走 backend `POST /api/v1/contents/agent`（内部直接复用 App 的创建函数体），
    记忆会：过护栏 → 进 contents 表 → RQ 管线异步向量化 → **时间轴/检索/回响全通**。
    `client_generated_id = agent-memory-{memory_id}` 是确定性键：backend 原生幂等
    （重复调用返回既有记录），且删除时能按它找回。

    ## 降级策略（与 W2 检索同款）

    backend 不可达/未配置/超时/护栏拒收 ⇒ **记降级后继续**——agent 自己的
    `memories` 行已经写成功，镜像失败不回滚它（回滚会让"保存"这个用户可见
    动作因为增强功能失败而整体失败，那是更糟的取舍）。护栏拒收（422）保留
    agent 侧记忆——App 侧不留敏感内容是**有意的**。

    ⚠️ 2026-10-14 更正（台账 §7.12）：原写"记日志后继续"，而实现里有两处
    **完全不记**（裸 `return`）或只记 INFO——生产里等于隐形。现统一走
    `_note_degrade`：**计数**（`/health` 的 `degradation` 可查）＋ 首次告警。
    T10 后 HTTP 异常由统一 backend client 归一化（``BackendUnavailable`` /
    ``BackendContractError``），本函数只负责分类降级；调用方仍保留 try/except
    双保险，镜像失败绝不回滚已经成功的 canonical 写入。

    ## 已知边界（诚实标注）

    · `topics` 已升出 extra 进契约 `tags` 字段 → contents.tags_json，App 详情页
      chips 可见（2026-10-08 W3）；`mood/people/category` 在 contents 仍无直接
      对应列，留在 `extra`（JSONB，会随管线进 Qdrant payload）——App UI 暂不展示。
    · 镜像到可检索有延迟（RQ low 队列异步向量化，正常秒级~十秒级）。
      与 App 自身创建的语义一致，不是镜像特有的问题。
    """
    import os

    if os.getenv("AGENT_MIRROR_TO_APP", "1").strip().lower() in {"0", "false", "no"}:
        _note_degrade("mirror_api_disabled", memory_id=memory_id)
        return
    backend = get_backend_client()
    if not backend.configured:
        # 记忆不进 App 时间轴而无人知晓，是台账 §7.12 记录过的隐形降级；
        # 这里首次 WARNING + 计数进 /health，绝不静默 return。
        _note_degrade("mirror_skipped_no_token", memory_id=memory_id)
        return

    body = {
        "content_type": "text",
        "text": content,
        "source": "agent",
        "client_generated_id": f"agent-memory-{memory_id}",
        "extra": {
            "agent_memory_id": memory_id,
            "mood": mood,
            "topics": topics or [],
            "people": people or [],
            "category": category,
        },
    }
    if location:
        body["remark"] = f"地点：{location}"[:2000]
    # W3（2026-10-08）：L3 主题升出 extra → 契约 tags 字段。topics 只放 extra 时
    # App 完全看不见（客户端只展示 tags_json）；backend 侧仅对 source=agent 落库
    # 到 tags_json（App 详情页 chips），且管线打标是合并语义，不会被冲掉。
    if topics:
        body["tags"] = list(topics)

    try:
        result = backend.mirror_content(body)
    except BackendError as exc:
        # 422 = 护栏拒收（App 侧不留敏感内容，**有意为之**，不是故障）；其余是真故障。
        # 两者都要计数：前者意味着"这条记忆只在 agent 里、App 永远看不到"。
        if exc.kind == "contract":
            _note_degrade("mirror_guard_rejected", first_level=logging.INFO, memory_id=memory_id)
        else:
            _note_degrade("mirror_failed", first_level=logging.ERROR, memory_id=memory_id, detail=exc.kind)
        return
    from yishu.observability import log_event

    log_event("mirror_ok", memory_id=memory_id, content_id=result.data.get("id"))


def _unmirror_memory_from_app(memory_id: Any) -> None:
    """删除 agent 记忆时同步删 App 侧镜像（幂等：没镜像过也不报错）。"""
    import os

    if os.getenv("AGENT_MIRROR_TO_APP", "1").strip().lower() in {"0", "false", "no"}:
        _note_degrade("unmirror_api_disabled", memory_id=memory_id)
        return
    backend = get_backend_client()
    if not backend.configured:
        # 旧实现是静默裸 return：agent 删了、App 镜像还在 ⇒ 用户看到"删不掉"。
        # 降级可以，隐形不行。
        _note_degrade("unmirror_skipped_no_token", memory_id=memory_id)
        return
    try:
        result = backend.unmirror_content(f"agent-memory-{memory_id}")
    except BackendError as exc:  # noqa: BLE001 —— 镜像删除失败不阻断主删除
        _note_degrade("unmirror_failed", memory_id=memory_id, detail=exc.kind)
        return
    from yishu.observability import log_event

    log_event("unmirror_ok", memory_id=memory_id, deleted=bool(result.data.get("deleted")))


def _jsonable(value: Any) -> Any:
    """把 DB 取出的非 JSON 原生类型（datetime/date/Decimal）转成字符串。

    2026-10-04 踩坑：`created_at` 从 SQLAlchemy 取出是 `datetime`，
    `save_memory` 末尾的 `json.dumps(...)` 直接抛
    `TypeError: Object of type datetime is not JSON serializable`
    ⇒ 工具失败 ⇒ LLM 反复重试同一个工具。

    这与上面那个 SQL 错误**互相掩盖**：关联查询坏时返回空列表、json 不崩；
    关联查询修好后 json 崩——修一个暴露另一个。

    统一在**数据源头**（联想函数返回值）归一化，
    避免在 24 处 `json.dumps` 逐个加 `default=str`。
    """
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _find_related_collections(
    client,
    user_id: str,
    exclude_id: int,
    topics: list[str] | None = None,
    content_type: str | None = None,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """搜索与当前收藏相关的历史收藏（按主题、类型匹配）"""
    related: list[dict[str, Any]] = []
    try:
        query = (
            client.table("knowledge_collections")
            .select("id, title, content_type, topics, created_at")
            .eq("user_id", user_id)
            .neq("id", exclude_id)
        )

        if content_type:
            query = query.eq("content_type", content_type)

        response = query.order("created_at", desc=True).limit(limit * 3).execute()
        raw = response.data if isinstance(response.data, list) else []
        data: list[dict[str, Any]] = [d for d in raw if isinstance(d, dict)]

        # 优先匹配同主题的
        if topics:
            topic_set = set(topics)
            for d in data:
                if len(related) >= limit:
                    break
                d_topics = d.get("topics")
                if isinstance(d_topics, list) and (topic_set & set(d_topics)):
                    related.append(d)

        # 不够则补充同类型的
        if len(related) < limit:
            existing = {r["id"] for r in related}
            for d in data:
                if len(related) >= limit:
                    break
                if d.get("id") not in existing:
                    related.append(d)

        # 格式化输出
        result = []
        for item in related[:limit]:
            result.append(
                {
                    "id": item.get("id"),
                    "title": item.get("title") or "无标题",
                    "content_type": item.get("content_type"),
                    "topics": item.get("topics") or [],
                    "created_at": item.get("created_at"),
                }
            )
        return result
    except Exception as e:
        logger.warning(f"联想相关收藏失败: {e}")
        return []


# ═══════════════════════════════════════════════════════════════════════════════
# 6 个记忆工具（WBS T11–T15 / T23）：全部只经 backend HTTP 契约。
# 收藏 5 + 抓取 1 在下方原样保留，不触碰其签名与行为。
# ═══════════════════════════════════════════════════════════════════════════════


def _read_entries(limit: int | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """读 canonical read model；不可用时空列表 + 原样 data（status=unavailable）。

    ``limit`` 只决定 ``entries`` 的条数（后端 1-100，默认 20）；不传时用后端
    默认值。``narrative`` 快照条数由后端固定，不随此参数变化（#46）。
    """
    backend = get_backend_client()
    data = backend.read_memory(limit=limit).data
    entries = [item for item in (data.get("entries") or []) if isinstance(item, dict)]
    return entries, data


def _parse_dt(value: Any) -> datetime | None:
    """兼容 date-only / ISO8601（含 Z）字符串；解析失败返回 None。"""
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text[:19]) if len(text) == 19 else datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _clamp_limit(value: Any, default: int = 10, upper: int = 50) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(1, min(number, upper))


# agent 侧轻量同义/时间改写：不引入新模型依赖，不做语义猜测。
_SYNONYMS: dict[str, str] = {
    "火锅": "聚餐 吃饭",
    "猫": "宠物 小猫",
    "旅行": "出游 旅游",
    "出游": "旅行 旅游",
    "开心": "高兴 愉快",
    "难过": "悲伤 低落",
    "工作": "职场 项目",
    "朋友": "同学 伙伴",
}
_YEAR_WORDS = {"去年": -1, "前年": -2}
_MONTH_WORDS = {"上个月": -1, "上月": -1}


def _time_window(query: str) -> tuple[str | None, str | None]:
    """从「去年/上个月/最近N天/今天」解析时间窗（只作召回权重，绝不硬过滤）。"""
    now = datetime.now(UTC)
    text = query or ""
    for word, delta in _YEAR_WORDS.items():
        if word in text:
            year = now.year + delta
            return f"{year}-01-01T00:00:00+00:00", f"{year}-12-31T23:59:59+00:00"
    for word, delta in _MONTH_WORDS.items():
        if word in text:
            month = now.month + delta
            year = now.year
            if month <= 0:
                month += 12
                year -= 1
            start = now.replace(year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0)
            end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(microseconds=1)
            return start.isoformat(), end.isoformat()
    match = re.search(r"最近\s*(\d+)\s*天", text)
    if match:
        days = max(1, min(int(match.group(1)), 3650))
        return (now - timedelta(days=days)).isoformat(), now.isoformat()
    if "今天" in text:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start.isoformat(), now.isoformat()
    if "昨天" in text:
        end = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return (end - timedelta(days=1)).isoformat(), end.isoformat()
    return None, None


def _build_alternates(
    query: str,
    category: str | None = None,
    mood: str | None = None,
    topics: list[str] | None = None,
) -> list[str]:
    """生成 ≤6 个独立改写票（原 q 之外的补充票）。"""
    base = (query or "").strip()
    candidates: list[str] = []
    if mood:
        candidates.append(f"{base} {mood}".strip())
    if category:
        candidates.append(f"{base} {category}".strip())
    if topics:
        candidates.append(f"{base} {' '.join(str(t) for t in topics)}".strip())
    # 时间词归一成绝对年份/月份，作为独立一票（时间只加权，不过滤）。
    for word, delta in _YEAR_WORDS.items():
        if word in base:
            candidates.append(base.replace(word, str(datetime.now(UTC).year + delta)))
            break
    for word, delta in _MONTH_WORDS.items():
        if word in base:
            month = datetime.now(UTC).month + delta
            year = datetime.now(UTC).year
            if month <= 0:
                month += 12
                year -= 1
            candidates.append(base.replace(word, f"{year}年{month}月"))
            break
    # 同义词扩展（每个词最多一票，避免 6 票全被一个词占满）。
    for word, replacement in _SYNONYMS.items():
        if len(candidates) >= 6:
            break
        if word in base:
            candidates.append(base.replace(word, replacement))
    out: list[str] = []
    seen = {base}
    for text in candidates:
        cleaned = " ".join((text or "").split())
        if not cleaned or cleaned in seen or len(cleaned) > 200:
            continue
        seen.add(cleaned)
        out.append(cleaned)
        if len(out) >= 6:
            break
    return out


def _hit_to_memory(hit: dict[str, Any], *, is_summary: bool) -> dict[str, Any]:
    """Recall Kernel 命中 → 工具可读结构；溯源字段一律原样透传。"""
    item = hit if isinstance(hit, dict) else {}
    text = str(item.get("text") or "")
    snippet = str(item.get("snippet") or "")
    return {
        "id": str(item.get("entry_id") or item.get("content_id") or ""),
        "entry_id": str(item.get("entry_id") or ""),
        "content": text or snippet,
        "text": text,
        "summary": snippet if is_summary else str(item.get("summary") or ""),
        "snippet": snippet,
        "evidence_id": str(item.get("evidence_id") or ""),
        "cite_as": str(item.get("cite_as") or ""),
        "column": str(item.get("column") or ("W" if is_summary else "S")),
        "source_kind": str(item.get("source_kind") or ("summary" if is_summary else "original")),
        "channel": str(item.get("channel") or ""),
        "content_id": str(item.get("content_id") or ""),
        "score": item.get("score"),
        "rrf_score": item.get("rrf_score"),
        "rrf_rank": item.get("rrf_rank"),
        "time_weight": item.get("time_weight"),
        "taken_at": item.get("taken_at"),
        "trace": item.get("trace"),
        "source": "recall_kernel",
    }


def _local_ilike_search(
    query: str | None,
    category: str | None,
    mood: str | None,
    topics: list[str] | None,
    limit: int,
) -> list[dict[str, Any]]:
    """**仅** backend 不可用时的显式降级：旧表 ilike + 客户端过滤。

    这里允许直连旧表（J2-1 的唯一例外），但调用方必须在返回体标
    ``degraded=true`` / ``status="unavailable"``，绝不冒充 Recall Kernel 结果。
    """
    try:
        client = _get_client()
        db_query = (
            client.table("memories")
            .select("id, content, summary, mood, topics, created_at")
            .eq("user_id", _get_user_id())
        )
        if category:
            cat_id = _category_id_legacy(client, category)
            if cat_id is not None:
                db_query = db_query.eq("category_id", cat_id)
        if mood:
            db_query = db_query.eq("mood", mood)
        if query:
            db_query = db_query.ilike("content", f"*{query}*")
        response = db_query.order("created_at", desc=True).limit(min(limit, 50)).execute()
        rows = response.data if isinstance(response.data, list) else []
        memories = [
            {
                "id": row.get("id"),
                "entry_id": "",
                "content": row.get("content"),
                "summary": row.get("summary"),
                "mood": row.get("mood"),
                "topics": row.get("topics") or [],
                "created_at": row.get("created_at"),
                "source": "local_ilike_fallback",
                "degraded": True,
            }
            for row in rows
            if isinstance(row, dict)
        ]
        if topics:
            topic_set = set(topics)
            memories = [m for m in memories if topic_set & set(m["topics"])]
        return _jsonable(memories)
    except Exception as exc:  # noqa: BLE001 —— 降级分支也不能把对话打挂
        _note_degrade("local_ilike_failed", exc_type=type(exc).__name__)
        return []


def _category_id_legacy(client, name: str) -> Any:
    """仅降级分支使用：分类名 → 旧表 category_id。"""
    try:
        resp = client.table("memory_categories").select("id").eq("name", name).limit(1).execute()
        rows = getattr(resp, "data", None)
        return rows[0].get("id") if rows else None
    except Exception:  # noqa: BLE001
        return None


def _degraded_search(
    query: str | None,
    category: str | None,
    mood: str | None,
    topics: list[str] | None,
    limit: int,
    reason: str,
) -> str:
    """统一构造"本地 ilike 降级"回执：degraded=true 且不冒充 grounded。"""
    _note_degrade("search_backend_unavailable", detail=reason)
    memories = _local_ilike_search(query, category, mood, topics, limit)
    return json.dumps(
        {
            "success": False,
            "status": "unavailable",
            "degraded": True,
            "mode": "local_ilike_fallback",
            "reason": reason,
            "gap": [f"backend_unavailable:{reason}"],
            "gaps": [f"backend_unavailable:{reason}"],
            "clarify": None,
            "query": query or "",
            "count": len(memories),
            "total": len(memories),
            "has_more": False,
            "latency_ms": 0,
            "trace": [],
            "memories": memories,
            "hits": [],
            "summaries": [],
            "_hint": (
                "这是本地模糊匹配的降级结果，不是完整召回；不得声称已全面检索记忆。"
                "如结果为空，请说「记忆服务暂不可用，暂时无法确认」，不要说「没有记录」。"
            ),
        },
        ensure_ascii=False,
    )


@tool
def save_memory(
    content: str,
    category: str | None = None,
    mood: str | None = None,
    topics: str | list[str] | None = None,
    location: str | None = None,
    people: str | list[str] | None = None,
    content_format: str | None = None,
    supersedes: str = "",
) -> str:
    """存一条记忆到账本（按消息与内容算幂等，同一句不会重复写）。
    要写一条记忆时（也就是调本工具时），先 `read_skill('record-memory')`——
    里面有两件容易做错的事：分类/证据怎么填，以及**存完不要在话里复述"记下了"**
    （应用会另外弹确认，复述等于说两遍）。
    用户在纠正旧记忆（说「记错了」「其实是」「改成」）时，走 `read_skill('revise-memory')` 的流程：
    带 `supersedes=旧 entry_id` 一次写完新的并关掉旧的——这样只留一条事实，不会两条并存。
    什么时候用：对方在讲自己的经历、想法、情绪、计划、反思。
    什么时候不用：外来的文章/帖子/截图 → 用 save_knowledge_collection。

    分类怎么判：有事件主体和时间线 → 事件；只说感受 → 情绪；观点判断 → 想法；
    说得出下一步的创意 → 灵感；主语是人 → 人物；主语是地方 → 地点；拿不准 → 待分类。
    情绪混着取最强的一个，看不出来用「平静」。
    主题一到两个：健康不含吃喝（吃喝归美食）；认知指观点与思考，不是心情。

    Args:
        content: 记忆原文，必填。
        category: 记忆分类七选一：情绪、事件、想法、灵感、人物、地点、待分类。
        mood: 情绪八选一：开心、平静、感恩、期待、悲伤、焦虑、愤怒、疲惫。
        topics: 主题一至两个（十三类）。可选：不传也能存，建议传。
        location: 地点，可选。
        people: 同行的人，可选。
        content_format: 内容形式，当前不落库；只在消息以「[语音输入]」开头时传 voice。
        supersedes: 要纠错的旧条目 entry_id（形如 m_ 后接 12 位十六进制），
            只从 search_memories / get_recent_memories 的返回值里取，**不要自己编**。
            传了它，后端会在同一事务里「写新条目 + 关闭旧条目（valid_to + superseded_by）」：
            任一步失败整笔不落库，不会留下两条并存。不纠正就不要传。

    Returns:
        JSON。成功：success=true、status=ok|idempotent、entry_id，
        并回显 category/mood/topics/people/location 与 related_memories。
        传了 supersedes 且成功时另有 superseded=true / supersedes=旧ID。
        status=rejected：没有写入（缺证据 / 内容为空 / 证据被拒 /
        旧条目不存在、不属于本人、已被关闭）——这时不要给用户回执，照实说没存上。
        status=unavailable：后端没连上，同样不要回执。

    注意：evidence 由系统注入，本工具不接受任何 ID 参数（supersedes 是**待关闭的
    旧条目**，不是证据）。
    """
    user_id = _get_user_id()
    # 证据铁律先于一切：没有 backend 注入的真实锚点就直接拒绝，绝不用模型自报兜底。
    try:
        message_id = _message_id()
    except PermissionError:
        return json.dumps(
            {
                "success": False,
                "status": "rejected",
                "reason": "missing_message_id",
                "entry_id": "",
                "message": "缺少真实消息锚点，无法保存记忆；请勿编造消息 ID。",
            },
            ensure_ascii=False,
        )
    content = _parse_content(content).strip()
    if not content:
        return json.dumps(
            {"success": False, "status": "rejected", "reason": "empty_content", "entry_id": ""},
            ensure_ascii=False,
        )
    topics = coerce_str_list(topics)
    people = coerce_str_list(people)
    # #55：supersedes 只做形状预检，语义（存在/归属/是否已关闭）由后端在同一事务
    # 里判——agent 侧查不到真实归属，不能凭本地列表冒充"校验通过"。
    supersedes = str(supersedes or "").strip()
    if supersedes and not _entry_id_valid(supersedes):
        return json.dumps(
            {
                "success": False,
                "status": "rejected",
                "reason": "invalid_supersedes",
                "entry_id": "",
                "message": "要纠正的旧条目 ID 形状不对；请先用 search_memories 找到真正的 entry_id，不要自己编。",
            },
            ensure_ascii=False,
        )

    from yishu.observability import log_event as _log_enter

    _log_enter(
        "save_memory_enter",
        content_len=len(content),
        has_category=bool(category),
        has_mood=bool(mood),
        topics_n=len(topics or []),
        has_message_id=bool(message_id),
    )

    validated = validate_memory_tags(category=category, mood=mood, content_format=content_format)
    backend = get_backend_client()

    # 两级判重只做**本地预检**（backend read model + 进程内缓存），
    # 跨进程幂等由 backend 的 entry_id 负责，agent 不再做旧表唯一索引处理。
    entries: list[dict[str, Any]] = []
    try:
        entries, _ = _read_entries()
    except BackendError as exc:
        _note_degrade("memory_read_for_dedup_failed", detail=exc.kind)
    existing_id, match_kind = _find_existing_memory(content, user_id, entries)
    # 纠正路径（#55）：前缀近似判重会误拦"写法相近但事实不同"的纠正（例如把
    # "养了一只猫"改成"养了两只猫"这类长句的局部改动）。带 supersedes 时只认
    # 逐字相同（内容没变，确实无需再写），近似命中一律放行给后端事务处理。
    if existing_id and supersedes and match_kind != "exact":
        existing_id = None
    if existing_id:
        from yishu.observability import log_event

        log_event("save_memory_dedup", entry_id=existing_id, match=match_kind, content_len=len(content))
        if supersedes:
            # 纠正路径下没有写新行 ⇒ 旧条目也**没有**被关闭，不能对用户说"改好了"。
            same_as_old = existing_id == supersedes
            return json.dumps(
                {
                    "success": True,
                    "duplicate": True,
                    "status": "idempotent",
                    "entry_id": existing_id,
                    "supersedes": supersedes,
                    "superseded": False,
                    "message": (
                        "纠正后的内容与旧条目一字不差，旧条目保持原样，不需要改。"
                        if same_as_old
                        else "这条内容账本里已经有了，本次没写新条目，旧条目也未被关闭；"
                        "如果确实要合并，请换一种更准确的写法。"
                    ),
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "success": True,
                "duplicate": True,
                "status": "idempotent",
                "entry_id": existing_id,
                "message": "这条内容已经保存过了，无需重复保存。请直接回复用户。",
            },
            ensure_ascii=False,
        )

    entry_id = _entry_id_for(content, user_id, message_id)
    valid_from, recorded_at = _iso_now()
    entry: dict[str, Any] = {
        "entry_id": entry_id,
        "person_id": "p1",
        "text": content,
        "kind": "episode",
        "layer": "narrative",
        "evidence": [{"type": "message_id", "id": message_id}],
        "valid_from": valid_from,
        "recorded_at": recorded_at,
        "summary": content[:120],
        "story_arc": "",
        "category": validated["category"],
        "mood": validated["mood"],
        "topics": topics,
        "confidence": 0.6,
        "sensitivity": "normal",
        "operation_id": f"save:{entry_id}",
    }
    # 只在真正要纠正时才带字段：backend 的 wire 模型是 extra="forbid"，
    # 老后端（未升级）收到空串字段也会 422，所以空值一律不发。
    if supersedes:
        entry["supersedes"] = supersedes

    try:
        result = backend.write_memory(entry).data
    except BackendUnavailable as exc:
        _note_degrade("memory_write_unavailable", detail=exc.kind)
        return json.dumps(
            {
                "success": False,
                "status": "unavailable",
                "entry_id": entry_id,
                "reason": f"backend_{exc.kind}",
                "message": "记忆服务暂不可用，本次未写入；请稍后重试。",
            },
            ensure_ascii=False,
        )
    except BackendError as exc:
        return json.dumps(
            {
                "success": False,
                "status": "rejected",
                "entry_id": entry_id,
                "reason": f"backend_{exc.kind}",
                "message": "记忆写入被服务拒绝，请稍后重试。",
            },
            ensure_ascii=False,
        )

    status = str(result.get("status") or "")
    if status == "rejected":
        # #55：纠正失败必须给出可行动的原因，不能统一说"证据校验未通过"。
        first = result.get("results") or [{}]
        detail = first[0] if isinstance(first, list) and first and isinstance(first[0], dict) else {}
        reason = str(detail.get("reason") or result.get("reason") or "evidence_rejected")
        messages = {
            "supersedes_not_found": "要纠正的旧条目不存在，本次没有写入；请重新 search_memories 确认。",
            "supersedes_foreign_entry": "要纠正的旧条目不属于当前用户，本次没有写入。",
            "supersedes_already_closed": "要纠正的旧条目已经被关闭过，本次没有写入。",
            "invalid_supersedes": "要纠正的旧条目 ID 形状不对，本次没有写入。",
        }
        return json.dumps(
            {
                "success": False,
                "status": "rejected",
                "entry_id": entry_id,
                "reason": reason,
                "supersedes": supersedes,
                "superseded": False,
                "message": messages.get(reason, "记忆未写入：证据校验未通过。"),
            },
            ensure_ascii=False,
        )
    if status not in {"ok", "idempotent"}:
        return json.dumps(
            {"success": False, "status": "unknown", "reason": "unknown_status", "entry_id": entry_id},
            ensure_ascii=False,
        )

    _remember_for_dedup(user_id, entry_id, content)
    related = _related_from_entries(entries, entry_id, topics=topics)
    # 镜像到 App contents 是增强能力：失败只计数，不回滚已经成功的 canonical 写入。
    try:
        _mirror_memory_to_app(
            entry_id,
            content,
            mood=validated["mood"],
            topics=topics,
            people=people,
            location=location,
            category=validated["category"],
        )
    except Exception as exc:  # noqa: BLE001 —— 双保险
        logger.warning("记忆镜像失败(不影响保存): %s", exc)

    # 旧条目是否真的被关闭，以后端回执为准（本地只有"请求带了 supersedes"这一事实）。
    results = result.get("results")
    first_result = results[0] if isinstance(results, list) and results and isinstance(results[0], dict) else {}
    superseded = bool(supersedes) and status == "ok" and bool(first_result.get("superseded"))

    return json.dumps(
        {
            "success": True,
            "status": status,
            "duplicate": status == "idempotent",
            "entry_id": entry_id,
            "supersedes": supersedes,
            "superseded": superseded,
            "message": "记忆已经存在，本次未重复添加。"
            if status == "idempotent"
            else "记忆已成功保存" + ("（旧条目已关闭）" if superseded else ""),
            "category": validated["category"],
            "mood": validated["mood"],
            "topics": topics or [],
            "people": people,
            "location": location,
            "related_memories": related,
            "_hint": (
                "保存结果由应用的记忆卡片呈现。直接回应对方讲的具体细节，日常分享用陈述句自然收住。"
                "有 related_memories 就自然提一句，最多一条。"
                + ("这是纠正，说'改过来了'即可，不要提新旧两条。" if superseded else "")
            ),
        },
        ensure_ascii=False,
    )


@tool
def search_memories(
    query: str | None = None,
    category: str | None = None,
    mood: str | None = None,
    topics: list[str] | None = None,
    limit: int = 10,
) -> str:
    """搜记忆。主路径走后端召回，本地模糊匹配只在后端不可用时降级。
    怎么用：把对方的说法改成一句 query，再把口语里的线索放进 alternates。

    Args:
        query: 一句自然语言查询；可选。不给时按 category/mood/topics 或最近记忆搜。
        category: 只参与查询改写（猜对方可能指哪一类），不是硬过滤。
        mood: 同上。对方没提情绪就不传。
        topics: 主题词，参与改写，不是硬过滤。
        limit: 返回条数，默认 10。

    Returns:
        JSON。status 三态：grounded / partial / empty。
        带 clarify 时按它问一句；gap 是缺什么，不要自己编「没找到的原因」。
        degraded=true 表示走的是本地降级，结果可能不全，要跟用户说清。

    重要：category/mood/topics 不会过滤结果，不要说「只找到某类的」。
    时间范围不在参数里，是从 query 文本里解析的（「去年」「上个月」「最近三天」）。
    """
    if os.getenv("AGENT_BACKEND_SEARCH", "1").strip().lower() in {"0", "false", "no"}:
        return _degraded_search(query, category, mood, topics, _clamp_limit(limit), "search_api_disabled")
    if not get_backend_client().configured:
        return _degraded_search(query, category, mood, topics, _clamp_limit(limit), "backend_not_configured")

    text = (query or "").strip()
    if not text:
        text = " ".join([str(category or ""), str(mood or ""), *(str(t) for t in (topics or []))]).strip()
    if not text:
        text = "看看我的记忆"
    time_from, time_to = _time_window(text)
    payload: dict[str, Any] = {
        "q": text[:200],
        "alternates": _build_alternates(text, category, mood, topics),
        "layers": ["narrative", "fact_claim"],
        "mode": "evidence",
        "limit": _clamp_limit(limit),
    }
    if time_from:
        payload["time_from"] = time_from
    if time_to:
        payload["time_to"] = time_to

    try:
        data = get_backend_client().search(payload).data
    except BackendUnavailable as exc:
        return _degraded_search(query, category, mood, topics, _clamp_limit(limit), f"backend_{exc.kind}")
    except BackendError as exc:
        return _degraded_search(query, category, mood, topics, _clamp_limit(limit), f"backend_{exc.kind}")

    hits = [h for h in (data.get("hits") or []) if isinstance(h, dict)]
    summaries = [h for h in (data.get("summaries") or []) if isinstance(h, dict)]
    memories = [_hit_to_memory(hit, is_summary=False) for hit in hits]
    memories.extend(_hit_to_memory(hit, is_summary=True) for hit in summaries)
    status = str(data.get("status") or "grounded")
    gap = list(data.get("gap") or [])
    if not gap and data.get("gaps"):
        gap = list(data.get("gaps") or [])
    hint = ""
    if status == "partial":
        hint = "只召回到了部分记忆（有通道缺口），说「记得不太全」就行。"
    elif data.get("clarify"):
        hint = f"查询较模糊，请先向用户澄清：{data.get('clarify')}"
    elif status == "empty":
        hint = "已确认没有匹配记忆，可以如实告诉用户。"

    from yishu.observability import log_event

    log_event(
        "recall_kernel_ok",
        status=status,
        hits=len(hits),
        summaries=len(summaries),
        alternates=len(payload["alternates"]),
        gap_n=len(gap),
    )
    return json.dumps(
        {
            "success": True,
            "status": status,
            "count": len(memories),
            "memories": memories,
            "hits": hits,
            "summaries": summaries,
            "gap": gap,
            "gaps": list(data.get("gaps") or gap),
            "clarify": data.get("clarify"),
            "reason": data.get("reason") or "",
            "trace": data.get("trace") or [],
            "sensitive_filtered": bool(data.get("sensitive_filtered")),
            "total": data.get("total", len(memories)),
            "has_more": bool(data.get("has_more")),
            "latency_ms": data.get("latency_ms", 0),
            "degraded": bool(data.get("degraded")),
            "query": data.get("query") or text,
            "intent": data.get("intent") or "auto",
            "_hint": hint,
        },
        ensure_ascii=False,
    )


@tool
def get_recent_memories(days: int = 7, limit: int = 20) -> str:
    """取最近的记忆（只读叙事层）。
    Args:
        days: 回看天数，默认 7。
        limit: 返回条数，默认 20，上限 100。

    真实上限：后端按 `limit` 直接截取 entries（1-100），所以 limit=100 时确实能
    拿到最多 100 条；`days` 是拿到之后的时间过滤，若窗口内条数不足就少于 limit。
    `narrative` 字段是每轮注入用的精简快照，恒为后端固定条数（当前 5 条），
    不要拿它当"全部记忆"。

    Returns:
        JSON。成功时 memories 含 entry_id、content、summary、valid_from、
        recorded_at 等，没有分类/情绪字段——不要假装有。
        status=unavailable 表示服务没连上，不要据此说「你没有记忆」。
    """
    try:
        days_n = max(0, min(int(days), 3650))
    except (TypeError, ValueError):
        days_n = 7
    want = _clamp_limit(limit, default=20, upper=100)
    cutoff = datetime.now(UTC) - timedelta(days=days_n)
    try:
        # #46：把 limit 透传给后端，而不是让后端固定只给 5 条再本地二次截断。
        entries, data = _read_entries(limit=want)
    except BackendError as exc:
        _note_degrade("memory_read_unavailable", detail=exc.kind)
        return json.dumps(
            {
                "success": False,
                "status": "unavailable",
                "period_days": days_n,
                "count": 0,
                "memories": [],
                "reason": f"backend_{exc.kind}",
                "_hint": "记忆服务暂不可用，不要告诉用户「没有记忆」。",
            },
            ensure_ascii=False,
        )

    status = str(data.get("status") or "ok")
    if status == "unavailable":
        return json.dumps(
            {
                "success": False,
                "status": "unavailable",
                "period_days": days_n,
                "count": 0,
                "memories": [],
                "note": data.get("note") or "",
                "_hint": "记忆服务暂不可用，不要告诉用户「没有记忆」。",
            },
            ensure_ascii=False,
        )

    selected: list[dict[str, Any]] = []
    for item in entries:
        if item.get("valid_to") is not None:
            continue
        moment = _parse_dt(item.get("valid_from")) or _parse_dt(item.get("recorded_at"))
        if moment is None or moment < cutoff:
            continue
        selected.append(
            {
                "id": item.get("entry_id"),
                "entry_id": item.get("entry_id"),
                "content": item.get("text"),
                "summary": item.get("summary") or "",
                "evidence_id": item.get("evidence_id") or "",
                "valid_from": item.get("valid_from"),
                "valid_to": item.get("valid_to"),
                "recorded_at": item.get("recorded_at"),
                "kind": item.get("kind"),
                "layer": item.get("layer"),
                "story_arc": item.get("story_arc") or "",
                "sensitivity": item.get("sensitivity"),
                "confidence": item.get("confidence"),
            }
        )

    def _sort_key(m: dict[str, Any]) -> datetime:
        return _parse_dt(m.get("recorded_at")) or _parse_dt(m.get("valid_from")) or datetime.min.replace(tzinfo=UTC)

    selected.sort(key=_sort_key, reverse=True)
    selected = selected[:want]
    return json.dumps(
        {
            "success": True,
            "status": status,
            "period_days": days_n,
            "count": len(selected),
            "memories": _jsonable(selected),
            "narrative": data.get("narrative") or [],
        },
        ensure_ascii=False,
    )


@tool
def get_memory_stats() -> str:
    """看账本计数：总条数、各层计数、最早与最近时间，以及分类/情绪/主题汇总。

    用户问的是总量或分布（「一共多少条」「都记了些什么」）时，先 `read_skill('review-memory')`
    确认该走计数、近期还是检索——三条路给出的东西不一样。
    Returns:
        JSON。总数看 total_memories；分类计数在 category_counts，
        情绪分布看 mood_distribution，主题分布看 topic_distribution。
        空标签归「未分类 / 未标注」，分类计数之和等于 active_entries。
        只给汇总数字，不返回单条正文、摘要或标签。

    用途：对方问「我存了多少」，或检索太模糊时先看一眼规模。
    """
    try:
        _, data = _read_entries()
    except BackendError as exc:
        _note_degrade("memory_stats_unavailable", detail=exc.kind)
        return json.dumps(
            {
                "success": False,
                "status": "unavailable",
                "total_memories": 0,
                "reason": f"backend_{exc.kind}",
                "_hint": "记忆服务暂不可用，不要告诉用户「没有任何记忆」。",
            },
            ensure_ascii=False,
        )
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else {}
    status = str(stats.get("status") or data.get("status") or "ok")
    if status == "unavailable":
        return json.dumps(
            {
                "success": False,
                "status": "unavailable",
                "total_memories": 0,
                "note": data.get("note") or "",
                "_hint": "记忆服务暂不可用，不要告诉用户「没有任何记忆」。",
            },
            ensure_ascii=False,
        )
    result: dict[str, Any] = {
        "success": True,
        "status": status,
        "total_memories": stats.get("total_entries", 0),
        "category_counts": stats.get("category_counts") or {},
        "mood_distribution": stats.get("mood_distribution") or {},
        "topic_distribution": stats.get("topic_distribution") or {},
    }
    result.update(stats)
    result["total_memories"] = stats.get("total_entries", 0)
    return json.dumps(_jsonable(result), ensure_ascii=False)


@tool
def update_memory_summary(entry_id: str, summary: str) -> str:
    """改一条已有记忆的摘要（不新增行）。
    Args:
        entry_id: 必填，字符串，形如 m_ 后接 12 位十六进制。不能用整数。
        summary: 新摘要，超过 120 字会被截断。

    Returns:
        status=updated 才是真改了；
        status=idempotent 表示之前已改过、本轮没变（success=false）；
        status=rejected 表示越权/不存在/已关闭/空摘要。

    只改摘要。要改内容本身，请用 save_memory(content=新事实, supersedes=旧entry_id)
    一次完成（后端同事务写新行 + 关旧行）；delete_memory 只用于"用户确实要删"。
    """
    entry_id = str(entry_id or "").strip()
    if not _entry_id_valid(entry_id):
        return json.dumps(
            {"success": False, "status": "rejected", "reason": "invalid_entry_id", "entry_id": entry_id},
            ensure_ascii=False,
        )
    new_summary = str(summary or "").strip()[:120]
    if not new_summary:
        return json.dumps(
            {"success": False, "status": "rejected", "reason": "empty_summary", "entry_id": entry_id},
            ensure_ascii=False,
        )
    # T17b（dev-c）：顶层必须显式带 op="update_summary"。不带 op 的同 entry_id
    # 请求仍是幂等 no-op（跨平台重试语义），只有显式更新路径才覆盖 summary。
    # text/evidence 一律不发：backend 强制复用 DB 里已绑定的真实证据。
    summary_hash = hashlib.sha256(f"{entry_id}:{new_summary}".encode()).hexdigest()[:16]
    payload: dict[str, Any] = {
        "entry_id": entry_id,
        "op": "update_summary",
        "summary": new_summary,
        "operation_id": f"summary:{entry_id}:{summary_hash}",
    }
    try:
        result = get_backend_client().write_memory(payload).data
    except BackendError as exc:
        return json.dumps(
            {"success": False, "status": "unavailable", "entry_id": entry_id, "reason": f"backend_{exc.kind}"},
            ensure_ascii=False,
        )
    status = str(result.get("status") or "")
    results = result.get("results") or []
    detail = results[0] if results and isinstance(results[0], dict) else {}
    reason = str(detail.get("reason") or result.get("reason") or "summary_update_failed")
    base = {"status": status, "entry_id": entry_id}
    # T17b：只有显式 "updated" 才是真的改了摘要。其余状态一律 success=false，
    # 且 message 明确说明"没有产生新变更"，杜绝向模型谎报"已更新"。
    if status == "updated":
        return json.dumps(
            {
                **base,
                "success": True,
                "changed": True,
                "summary": str(detail.get("summary") or new_summary),
                "evidence_reused": bool(detail.get("evidence_reused")),
                "message": "摘要已更新",
            },
            ensure_ascii=False,
        )
    if status == "idempotent":
        # operation_id 命中：相同摘要此前已写过。不是失败，但本轮没有新变更。
        return json.dumps(
            {
                **base,
                "success": False,
                "changed": False,
                "idempotent": True,
                "message": "相同摘要此前已更新过，本次未产生新变更；不要重复提交，也不要说刚刚改过。",
            },
            ensure_ascii=False,
        )
    if status == "rejected":
        # 200 + rejected 是业务拒绝（foreign_entry / entry_not_found / entry_closed /
        # empty_summary / invalid_entry_id / duplicate_entry_id），绝不当成功。
        return json.dumps(
            {
                **base,
                "success": False,
                "changed": False,
                "reason": reason,
                "message": f"摘要更新被拒绝，未生效（{reason}）；如实告知用户，不要声称已更新。",
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            **base,
            "status": "unavailable",
            "success": False,
            "changed": False,
            "reason": reason,
            "message": "后端返回未知状态，摘要更新未确认生效；不要声称已更新。",
        },
        ensure_ascii=False,
    )


@tool
def delete_memory(entry_id: str, superseded_by: str | None = None) -> str:
    """关闭一条记忆（软删，保留替代链，可追回）。

    **只用于用户明确要删掉这条记忆**（"把这条删了""不想留了"）。
    纠正事实不要用它：请改用 `save_memory(content=新事实, supersedes=旧ID)`，
    那是一次事务调用；"先写后删"两步会在中间失败时留下两条并存。

    Args:
        entry_id: 必填，m_ 后接 12 位十六进制。
        superseded_by: 可选，替代它的新条目 ID（仅在确有必要时用来留链）。

    Returns:
        success=true 时含 soft=true、valid_to、superseded_by。
        status=not_found 表示这条不存在，别猜「可能已经删过了」。
        idempotent=true 表示之前已经删过。

    删完照返回值说话：`undoable=true` 时告诉用户「删掉了，{restore_days} 天内想找回可以跟我说」；
    `undoable=false` 才是永久删除。不要自己判断能不能找回——看字段。
    """
    entry_id = str(entry_id or "").strip()
    if not _entry_id_valid(entry_id):
        return json.dumps(
            {"success": False, "status": "rejected", "reason": "invalid_entry_id", "entry_id": entry_id},
            ensure_ascii=False,
        )
    replacement = str(superseded_by or "").strip()
    if replacement and not _entry_id_valid(replacement):
        return json.dumps(
            {"success": False, "status": "rejected", "reason": "invalid_superseded_by", "entry_id": entry_id},
            ensure_ascii=False,
        )
    try:
        data = get_backend_client().delete_memory(entry_id, replacement).data
    except BackendError as exc:
        return json.dumps(
            {"success": False, "status": "unavailable", "entry_id": entry_id, "reason": f"backend_{exc.kind}"},
            ensure_ascii=False,
        )
    if not data.get("deleted"):
        return json.dumps(
            {"success": False, "status": "not_found", "entry_id": entry_id, "message": "未找到该记忆"},
            ensure_ascii=False,
        )
    # App 侧镜像清理是增强：失败只记日志，不回滚 canonical 软删除。
    try:
        _unmirror_memory_from_app(entry_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("记忆镜像删除失败(不影响软删除): %s", exc)
    return json.dumps(
        {
            "success": True,
            "status": "ok",
            "entry_id": entry_id,
            "deleted": True,
            "soft": bool(data.get("soft")),
            "idempotent": bool(data.get("idempotent")),
            "valid_to": data.get("valid_to"),
            "superseded_by": data.get("superseded_by"),
            # D-018：能不能找回，看这三个字段，不要凭印象说「永久」
            "undoable": bool(data.get("undoable", True)),
            "restore_days": data.get("restore_days"),
            "restore_until": data.get("restore_until"),
            "message": "记忆已软删除，可找回",
        },
        ensure_ascii=False,
    )


@tool
def save_knowledge_collection(
    content: str,
    content_type: str = "文章",
    title: str | None = None,
    author: str | None = None,
    source: str | None = None,
    topics: str | list[str] | None = None,
    image_url: str | None = None,
    mood: str | None = None,
    content_format: str | None = None,
) -> str:
    """收藏一条外部信息（文章、帖子、观点、数据、图片）。
    存的是网址或文章正文时，先 `read_skill('manage-collection')`——里面有正文长度上限
    与 title/author/source 的填写口径。
    什么时候用：内容来自外部，不是对方自己的经历。

    Args:
        content: 正文，必填。
        content_type: 文章、帖子、观点、数据、图片、其他，默认文章。
        title / author / source / image_url: 可选。
        topics: 主题一至两个，可选。mood: 情绪，可选。

    Returns:
        JSON，成功含 collection_id 与回显。ID 只用于后续删除/关联，不展示给用户。

    注意：收藏进的是本应用自己存的那一份，App 时间线里看不到——
    不要跟用户说「已经出现在你的时间线里」。同一条重复调用会产生多条，没有自动去重。
    """
    client = _get_client()

    # 参数宽松化（2026-10-05）：同 save_memory，模型会把数组传成 JSON 字符串
    topics = coerce_str_list(topics)

    # V3标签校验与归一化
    validated = validate_collection_tags(
        content_type=content_type,
        topics=topics,
        mood=mood,
        content_format=content_format,
    )

    try:
        # B2 是写：走 backend 服务间端点（授权闸在 backend），user_id 由后端
        # 从 X-On-Behalf-Of 身份取，agent 不再自报、更不直连 INSERT。
        data: dict[str, Any] = {
            "content": content,
            "content_type": validated["content_type"],
            "content_format": validated["content_format"],
        }

        if title:
            data["title"] = title
        if author:
            data["author"] = author
        if source:
            data["source"] = source
        if validated["topics"]:
            data["topics"] = validated["topics"]
        if validated["mood"]:
            data["mood"] = validated["mood"]
        if image_url:
            data["image_url"] = image_url

        response = get_backend_client().create_collection(data)
        saved = response.data if isinstance(response.data, dict) else {}
        item_id = saved.get("collection_id")

        if saved.get("saved") and item_id:
            user_id = _get_user_id()

            # 自动联想相关历史收藏
            related_cols = _find_related_collections(
                client, user_id, item_id, topics=validated["topics"], content_type=validated["content_type"], limit=3
            )

            # 同时联想相关个人记忆（按主题匹配）
            related_mems: list[dict[str, Any]] = []
            if validated["topics"]:
                try:
                    mem_resp = (
                        client.table("memories")
                        .select("id, content, mood, topics, created_at, memory_categories(name)")
                        .eq("user_id", user_id)
                        .order("created_at", desc=True)
                        .limit(20)
                        .execute()
                    )
                    raw_data = mem_resp.data if isinstance(mem_resp.data, list) else []
                    topic_set = set(validated["topics"])
                    related_mems: list[dict[str, Any]] = []
                    for m in raw_data:
                        if not isinstance(m, dict):
                            continue
                        m_topics = m.get("topics")
                        if not isinstance(m_topics, list):
                            continue
                        if not (topic_set & set(m_topics)):
                            continue
                        cat_data = m.get("memory_categories")
                        cat_name = cat_data.get("name") if isinstance(cat_data, dict) else None
                        related_mems.append(
                            {
                                "id": m.get("id"),
                                "content": m.get("content"),
                                "mood": m.get("mood"),
                                "topics": m_topics,
                                "category": cat_name,
                                "created_at": m.get("created_at"),
                            }
                        )
                        if len(related_mems) >= 3:
                            break
                except Exception as e:
                    logger.warning(f"联想相关记忆失败: {e}")

            return json.dumps(
                {
                    "success": True,
                    "collection_id": item_id,
                    "message": "知识收藏已成功保存",
                    "content_type": validated["content_type"],
                    "title": title,
                    "topics": validated["topics"],
                    "mood": validated["mood"],
                    "related_collections": related_cols,
                    "related_memories": related_mems,
                    "_hint": (
                        "回复里只说已存好，不报 collection_id、content_format 或回执模板；"
                        "有 related_memories 或 related_collections 就自然提一句，最多一条。"
                    ),
                },
                ensure_ascii=False,
            )
        else:
            return json.dumps({"success": False, "message": "保存失败，未返回数据"}, ensure_ascii=False)

    except BackendError:
        logger.warning("收藏写端点不可用", exc_info=True)
        return json.dumps(
            {"success": False, "message": "收藏服务暂不可用，请如实告知用户稍后再试"},
            ensure_ascii=False,
        )
    except APIError as e:
        # 2026-11-28（G3）：原先 `raise Exception(e.message)` 让模型只看到
        # "Exception"、丢失三态语义，还可能触发重试。改为与 BackendError 分支
        # 同款的结构化失败返回；异常原文（含 DSN/路径）只进日志不进 LLM 上下文。
        logger.error("保存知识收藏失败: %s", e.message)
        return json.dumps(
            {"success": False, "message": "收藏服务暂不可用，请如实告知用户稍后再试"},
            ensure_ascii=False,
        )


@tool
def search_knowledge_collections(
    query: str | None = None, content_type: str | None = None, topics: list[str] | None = None, limit: int = 10
) -> str:
    """在本应用自己存的那份收藏里搜（搜不到 App 侧的星标收藏）。
    Args:
        query: 关键词，可选。
        content_type: 必须传中文枚举（文章/帖子/观点/数据/图片/其他）。
        topics: 主题，只在返回的这一页里做二次过滤，可能漏。
        limit: 默认 10，上限 50。

    Returns:
        JSON。count 为 0 只说明这个库里没有，不要说「你没收藏过」。
    """
    client = _get_client()

    try:
        query_builder = client.table("knowledge_collections").select("*").eq("user_id", _get_user_id())

        if query:
            # PostgREST 语义：`*` 才是通配。原先传 `%{query}%` 会被 `_pg_pattern`
            # 转义成字面量 `\%...\%` ⇒ 永远匹配不到（收藏搜索实际一直是坏的）。
            query_builder = query_builder.ilike("content", f"*{query}*")
        if content_type:
            query_builder = query_builder.eq("content_type", content_type)

        # limit 必须夹紧：模型可以传 10^6 级别的值，无上限会把整表拉进内存
        # （与 search_memories 的 min(limit, 50) 保持同一口径）。
        response = query_builder.order("created_at", desc=True).limit(min(int(limit), 50)).execute()

        data: list[dict[str, Any]] = response.data if response.data else []

        # 过滤topics（客户端过滤）
        filtered_data = data
        if topics:
            filtered_data = [
                item
                for item in filtered_data
                if isinstance(item.get("topics"), list) and any(t in item.get("topics", []) for t in topics)
            ]

        return json.dumps(
            {"success": True, "count": len(filtered_data), "collections": filtered_data}, ensure_ascii=False
        )

    except APIError as e:
        logger.error(f"搜索知识收藏失败: {e.message}")
        raise Exception(f"搜索知识收藏失败: {e.message}") from e


@tool
def get_knowledge_summary(topics: list[str] | None = None, days: int = 7) -> str:
    """本应用存的那份收藏的统计：数量与分布，按最近 N 天。
    Args:
        topics: 限定主题，可选。
        days: 必须是整数天，默认 7。传字符串会直接报错。

    Returns:
        JSON，含 total_collections、type_distribution、topic_distribution。
        只统计本应用存的那份，不含 App 侧的星标收藏。
    """
    client = _get_client()

    try:
        from datetime import timedelta

        cutoff_date = datetime.now(UTC) - timedelta(days=days)

        query_builder = (
            client.table("knowledge_collections")
            .select("*")
            .eq("user_id", _get_user_id())
            .gte("created_at", cutoff_date.isoformat())
        )

        if topics:
            response = query_builder.execute()
            data: list[dict[str, Any]] = response.data if response.data else []
            data = [
                item
                for item in data
                if isinstance(item.get("topics"), list) and any(t in item.get("topics", []) for t in topics)
            ]
        else:
            response = query_builder.execute()
            data: list[dict[str, Any]] = response.data if response.data else []

        # 统计
        total_count = len(data)
        type_counts: dict[str, int] = {}
        topic_counts: dict[str, int] = {}

        for item in data:
            # 类型统计
            ctype = item.get("content_type", "other")
            type_counts[ctype] = type_counts.get(ctype, 0) + 1

            # 主题统计
            item_topics = item.get("topics", [])
            if isinstance(item_topics, list):
                for t in item_topics:
                    topic_counts[t] = topic_counts.get(t, 0) + 1

        return json.dumps(
            {
                "success": True,
                "period_days": days,
                "total_collections": total_count,
                "type_distribution": type_counts,
                "topic_distribution": topic_counts,
            },
            ensure_ascii=False,
        )

    except APIError as e:
        logger.error(f"获取知识总结失败: {e.message}")
        raise Exception(f"获取知识总结失败: {e.message}") from e
