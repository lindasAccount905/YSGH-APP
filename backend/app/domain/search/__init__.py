"""RAG 检索服务包（B2 设计：混合检索 + 路由分层）—— domain/search.py 拆包（F6）

管线（B2 4.1）：
  query → Query 改写（LLM：时间表达/实体抽取）→ 路由（文本/图片/混合）
  → dense+sparse 双路召回（Qdrant RRF）→ payload filter
  → bge-reranker 粗排（占位：M1 后接）→ 溯源

Mock 说明：未配置 DASHSCOPE_API_KEY 时，改写/路由走规则兜底（可测可联调），
M1 门禁（Top3≥70% + P95<3s）以规则兜底版本为基线。

模块划分（F6 拆包，2026-08-27，行为等价）：
  intent.py      意图分类与路由（_classify_query_intent / _route_query）
  rewrite.py     查询改写（_rewrite_query：时间表达/NER/LLM）
  recall.py      检索召回与组装（_merge_recalls / _boost_exact_matches /
                 _assemble_hits + 共享并发信号量 _search_semaphore）
  image.py       以图搜图（search_by_image + caption 缓存；2026-11-01 起
                 图片路 + caption 文本路双路融合 = 照片→全模态）
  audio.py       音频检索（search_by_audio：ASR 转写 → 复用 search = 音频→全模态）
  pg_fallback.py Qdrant 降级 PG 全文检索（_pg_fallback_search）

对外契约不变：search / search_by_image 主入口 + 全部内部函数经本包重导出，
外部 `from app.domain.search import ...` 均保持可解析。
"""
from __future__ import annotations

import logging
import os
import time

from app.core.config import settings
from app.domain.search.audio import search_by_audio, transcribe_for_search
from app.domain.search.image import (
    _CAPTION_CACHE_MAX,
    _CAPTION_CACHE_TTL_SECONDS,
    _cached_image_caption,
    _caption_cache,
    _caption_cache_lock,
    _search_by_image_impl,
    search_by_image,
)
from app.domain.search.intent import (
    _CLASS_RULES,
    _classify_query_intent,
    _resolve_intent,
    _route_query,
)
from app.domain.search.pg_fallback import _pg_exact_search, _pg_fallback_search
from app.domain.search.recall import (
    SEARCH_CONCURRENCY,
    _assemble_hits,
    _boost_exact_matches,
    _fuse_recalls_rrf,
    _merge_recalls,
    _mixed_recalls,
    _search_semaphore,
)
from app.domain.search.recall_kernel import RecallKernel, detect_ambiguity
from app.domain.search.rewrite import _TIME_PATTERNS, _rewrite_query
from app.domain.search.rrf import (
    RRF_K,
    FusedItem,
    normalize_alternates,
    rerank_within_column,
    rrf_fuse,
    time_proximity_weight,
)
from app.infra.embedding import encode_query
from app.infra.rerank import rerank, rerank_auto_enabled
from app.infra.search_filters import normalize_filters
from app.infra.vector_store import CONTENT_TYPE_PHOTO, get_store
from app.ports.search import SearchHit, SearchQuery, SearchResult

logger = logging.getLogger("yishu.rag")

__all__ = [
    "DomainSearchService",
    "RecallKernel",
    "RRF_K",
    "FusedItem",
    "detect_ambiguity",
    "normalize_alternates",
    "rerank_within_column",
    "rrf_fuse",
    "time_proximity_weight",
    "SEARCH_CONCURRENCY",
    "search",
    "search_by_image",
    "search_by_audio",
    "transcribe_for_search",
    # intent
    "_CLASS_RULES",
    "_classify_query_intent",
    "_resolve_intent",
    "_route_query",
    # rewrite
    "_TIME_PATTERNS",
    "_rewrite_query",
    # recall
    "_search_semaphore",
    "_merge_recalls",
    "_fuse_recalls_rrf",
    "_mixed_recalls",
    "_boost_exact_matches",
    "_assemble_hits",
    # pg_fallback
    "_pg_fallback_search",
    # image
    "_CAPTION_CACHE_MAX",
    "_CAPTION_CACHE_TTL_SECONDS",
    "_cached_image_caption",
    "_caption_cache",
    "_caption_cache_lock",
    "_search_by_image_impl",
]


def _apply_answerability_gate(hits: list[SearchHit]) -> list[SearchHit]:
    """answerability 拒答闸门（all-or-nothing，2026-10-23）。

    只认 LLM 精排**明确给出**的判定（`trace["llm_answerable"]` 为 True/False）：

    · 没有任何明确判定（mock / 无 key / 解析失败 / 精排关闭）→ 原样返回（fail-open，
      不能让拒答不可用把搜索结果清空）；
    · 只要有一条判「能回答」→ 原样返回（**不按条剔除**：逐条删会误伤 hit_rate@3，
      且不能回答的候选本来就被 llm_rerank 压到队尾）；
    · 全部明确判「不能回答」→ 返回空，即「我没有这条记忆」。

    门禁口径：真实负样本上 negative_error_rate ≤0.05，同时 hit_rate@3 不低于基线。
    """
    if not hits:
        return hits
    judged = [h for h in hits if h.trace.get("llm_answerable") is not None]
    if not judged or any(h.trace.get("llm_answerable") for h in judged):
        return hits
    logger.info("answerability 拒答：%d 条候选全部判为不可回答 → 返回空", len(judged))
    return []


def _trace_num(trace, key: str) -> float:
    """从 trace 里安全取数值，**兼容 dict 与模型对象两种形态**。

    2026-10-31 踩坑：一开始只写成 `trace.get(key)`，而生产里 `h.trace` 是 pydantic 模型
    （不是 dict）⇒ 抛 AttributeError，被外层的 `except` 吞掉后**逐条都判为"保留"**，
    相关性门槛看起来加了、实际一条都没过滤（设备上复测仍是 10 条无关结果）。
    这里显式两种形态都处理，取不到一律返回 0.0。
    """
    if trace is None:
        return 0.0
    val = None
    if isinstance(trace, dict):
        val = trace.get(key)
    else:
        val = getattr(trace, key, None)
    try:
        return float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _class_routing_mode() -> str:
    """类目路由模式（2026-11-25 实验用）：

    - `hard`（默认）：保持原行为，`content_class` 硬过滤；
    - `off`：不做类目过滤，测“去掉硬过滤”的召回上界；
    - `soft`：不过滤，命中类目的候选 RRF 分 ×1.1（原型，仅用于对照）。
    红线：只放松 `content_class` 这一条；user_id/软删/敏感/时间/地点仍是硬约束。
    """
    mode = os.environ.get("RAG_CLASS_ROUTING_MODE", "hard").lower()
    return mode if mode in {"hard", "soft", "off"} else "hard"


def _apply_class_soft_boost(hits: list[dict], class_filter: str) -> list[dict]:
    """软路由原型：类目匹配的候选分数 ×1.1，然后重排（不改候选集）。"""
    if not class_filter:
        return hits
    for h in hits:
        if h.get("content_class") == class_filter:
            h["score"] = round(float(h.get("score") or 0.0) * 1.1, 6)
    return sorted(hits, key=lambda x: float(x.get("score") or 0.0), reverse=True)


def _recall_limit() -> int:
    """召回窗口（2026-11-25 消融用）：默认 50，行为与改动前等价。

    仅用于评测/深度消融：`RAG_RECALL_LIMIT=20/50/100` 控制双路召回的 limit。
    生产不设该环境变量即保持 50；它不是业务配置，不写进 config/env 模板。
    """
    try:
        return max(1, int(os.environ.get("RAG_RECALL_LIMIT", "50")))
    except ValueError:
        return 50


def search(q: SearchQuery, db=None, user_id: str | None = None, collection: str | None = None) -> SearchResult:
    """描述性搜索主链路（API-003/RET-001~018 前置）

    user_id：溯源回填 contents 时按用户隔离（修复：原占位文本无真实内容）。
    collection：检索目标 collection（默认生产 yishu_contents；RAG 基准评测传
    yishu_benchmark 独立库，避免基准数据混入真实检索结果）。

    P2-01：并发上限（信号量阻塞排队，不放任线程池被推理占满）。
    """
    with _search_semaphore:
        return _search_impl(q, db=db, user_id=user_id, collection=collection)


def _search_impl(q: SearchQuery, db=None, user_id: str | None = None, collection: str | None = None) -> SearchResult:
    """搜索实现体（被 search 信号量包裹）"""
    start = time.perf_counter()
    degraded = False
    # 2026-10-30（P2 C-5）：offset 分页的取数窗口。
    # 管线里每一处"最终截断"都要按 **offset+limit** 取，再在收尾处切片 `[offset:offset+limit]`：
    # 若仍按 limit 截断，offset>0 时切片起点已经越过整份结果 ⇒ 永远返回空页
    #（而且看起来像"没搜到"，不报错——最难查的一类）。
    # offset=0 时 window == limit ⇒ 既有行为逐字节不变。
    window = q.offset + q.limit

    # 1. Query 改写 → 过滤条件（返回 NER 派生过滤，供空结果回退）
    rewritten, filters, ner_filters = _rewrite_query(q)
    # 用户隔离（2026-08-26 修复）：检索阶段即按 user_id 过滤（配合 vector_store._to_filter
    # 的 user_id 分支），此前仅溯源回填隔离——跨用户内容挤占召回窗口，
    # 数据多时新用户内容被挤出 top-k（api_smoke 门禁暴露）。
    if user_id:
        filters["user_id"] = str(user_id)
    # D05-3（2026-09-25 · P0）：**在降级 try 之前**校验过滤键——未知键抛
    # UnknownFilterKey（fail-closed），否则会被下面的 `except Exception` 吞掉，
    # 把"某个约束被静默丢弃"伪装成"Qdrant 降级、走 PG 兜底"。
    filters = normalize_filters(filters)

    # 2. 路由（B2：路由决定检索范围；C 方案 2026-11-01：三态 + 显式 intent 生效）
    # 此前 `_route_query` 只能返回 image/text，`SearchQuery.intent` 全仓零使用 ⇒
    # mixed 双路融合是死代码、含图词即锁死照片。现：auto → 规则路由三态；
    # 显式 text/image 覆盖路由（image = 用户明确"只要照片"的窄路，见 _resolve_intent）。
    intent = _resolve_intent(getattr(q, "intent", "auto"), _route_query(rewritten))
    if intent == "image":
        # FIX-1（2026-08-26）：过滤值用规范 "photo"（与生产 payload 一致；
        # 遗留 "image" 由 _to_filter 别名展开兼容）——此前 "image" 过滤
        # 在生产库恒不命中 photo 点，文字搜图/以图搜图空结果。
        filters.setdefault("content_types", [CONTENT_TYPE_PHOTO])

    # 2.5 P1-A 类目路由（2026-08-25）：text 意图 + 规则给出主导类别 → content_class
    # 过滤，把干扰类文档挡在召回路外（修复 descriptive 层召回缺口）；
    # 无主导类别/非 text 意图 → 不过滤；空结果在下方自动回退全量。
    # 修复（2026-08-25 调研）：类目判定跑【原始查询】而非改写结果——
    # 类别是用户意图属性，不应随改写漂移（改写版含"发酸"会误判 todo）。
    class_filter: str | None = None
    routing_mode = _class_routing_mode()
    if settings.class_routing_enabled and intent == "text" and routing_mode != "off":
        class_filter = _classify_query_intent(q.q)
        if class_filter and routing_mode == "hard":
            filters["content_class"] = class_filter

    # 3. 编码 + 召回
    try:
        dense, sparse = encode_query(rewritten)
        store = get_store()
        # eff_filters：最后一次成功产生 raw_hits 的过滤器（含回退后的），
        # 供双路召回的原查询路使用——此前直接复用 filters 会把回退前的
        # content_class 过滤带去原查询路，外部语料无该字段 → 原路恒空（2026-08-25 调研修复）。
        eff_filters = filters
        if intent == "mixed":
            # B2 mixed 双路融合（2026-08-19；C 方案 2026-11-01 接线生效）：
            # 照片路 + 全量路并行召回 → 去重合并（详见 recall._mixed_recalls）
            raw_hits = _mixed_recalls(store, dense, sparse, filters, collection=collection)
        else:
            raw_hits = store.search(dense, sparse, filters=filters, limit=_recall_limit(), collection=collection)
        # 空结果回退（2026-08-19）：仅 NER 派生过滤导致空结果时，去掉 NER 过滤重试
        # （语料缺 place/tags 元数据时防"过过滤空结果"；显式参数仍是硬约束）
        if not raw_hits and ner_filters:
            retry_filters = {k: v for k, v in filters.items() if k not in ner_filters}
            logger.info("NER 过滤空结果，回退重试（去掉 %s）", list(ner_filters))
            if intent == "mixed":
                raw_hits = _mixed_recalls(store, dense, sparse, retry_filters, collection=collection)
            else:
                raw_hits = store.search(
                    dense, sparse, filters=retry_filters,
                    limit=_recall_limit(), collection=collection,
                )
            eff_filters = retry_filters
        # 空结果回退（P1-A 2026-08-25）：类目过滤导致空结果 → 去掉 content_class 重试
        # （旧数据/外部语料无 content_class 字段时防误过滤；显式参数仍是硬约束）
        if not raw_hits and class_filter and routing_mode == "hard":
            retry_filters = {k: v for k, v in filters.items() if k != "content_class"}
            logger.info("类目过滤空结果，回退重试（去掉 content_class=%s）", class_filter)
            if intent == "mixed":
                raw_hits = _mixed_recalls(store, dense, sparse, retry_filters, collection=collection)
            else:
                raw_hits = store.search(
                    dense, sparse, filters=retry_filters,
                    limit=_recall_limit(), collection=collection,
                )
            eff_filters = retry_filters
        # 3.3 P0-A 双路召回（2026-08-25 调研后重写）：LLM 改写是【加性】不是替代——
        # 原查询路永远保留（用 eff_filters，与主路同口径），改写路只增不减：
        # 纠错/扩写生效时加召回，改写有害时原路兜底。此前实测 EXT recall 0.886→0.75
        # 的根因：①原路误用回退前 filters 恒空；②prompt 无差别改写短关键词。
        if rewritten != q.q and (q.q or "").strip():
            try:
                orig_dense, orig_sparse = encode_query(q.q)
                orig_hits = store.search(
                    orig_dense, orig_sparse, filters=eff_filters,
                    limit=_recall_limit(), collection=collection,
                )
                if orig_hits:
                    raw_hits = _merge_recalls([raw_hits, orig_hits], limit=_recall_limit())
            except Exception:  # noqa: BLE001 —— 原查询路失败不影响改写主路
                logger.warning("原查询双路召回失败，仅用改写路", exc_info=True)
    except Exception as exc:  # noqa: BLE001 —— Qdrant 不可用降级（API-009）
        logger.warning("Qdrant 检索降级: %s", exc)
        degraded = True
        # audit #16：降级不再返回空结果——改走 PG 全文检索兜底（ILIKE 多词 OR +
        # 命中数排序，tsvector 中文无内置 parser，ILIKE 为确定性零依赖方案）。
        raw_hits = _pg_fallback_search(q, rewritten, filters, db, user_id, window)

    # 3.2 **召回为空**也走 PG 兜底（2026-10-15 · 真机 + 集成双实测「刚记的内容搜不到」）
    #
    # 根因（代码实证）：worker **先提交 `status=done`、之后才写向量**
    # （`pipeline.py:445-447`（done+commit）→ `:461-463`（索引）），而 BGE-M3 编码 + Qdrant
    # upsert 要数十秒（冷启动尤甚）⇒ 紧跟 done 的检索正落在"**DB 有、Qdrant 还没这个点**"
    # 的时间窗内；而检索只对**已召回**的命中做 DB 回查校验，**不会把 DB-only 的内容补进来**
    # （`recall.py:142-143`）⇒ 那次检索返回 `200 + hits=[]`，且 `degraded=false`
    #（该标志原只在 Qdrant 抛异常时置位）⇒ **"还没索引"被伪装成"真的没有"** ✗。
    #
    # 口径：召回为空 ⇒ 用**已存在**的 PG 兜底再捞一次（零新增依赖）。
    #  · 只有**兜底真的捞到东西**时才置 `degraded=True`（如实告知"结果来自兜底、可能不完整"）；
    #    真·无结果时**不改** degraded（否则会把"就是没有"谎报成"系统降级" ✗）；
    #  · 有召回时本段不执行 ⇒ 原有路径行为**完全不变**（零风险）。
    if not raw_hits:
        fb_hits = _pg_fallback_search(q, rewritten, filters, db, user_id, window)
        if fb_hits:
            logger.info(
                "召回为空但 PG 兜底命中 %d 条（多为索引未就绪：done 已提交、向量尚未写入）",
                len(fb_hits),
            )
            degraded = True
            raw_hits = fb_hits

    # 3.2b **精确关键词独立召回**（2026-10-28）：
    # 此前 PG 只在上方 raw_hits 为空时兜底；只要 Qdrant 返回任意语义噪声，
    # 明确存在于内容/标签/事件标题里的关键词就可能完全进不了候选。
    # 这里始终做一次显式字段召回并合并；精确通道只看 SearchQuery 的硬过滤，
    # 不套用 NER/分类器推断条件。
    exact_hits = _pg_exact_search(q, db, user_id, limit=_recall_limit())
    if exact_hits:
        raw_hits = _merge_recalls([raw_hits, exact_hits], limit=_recall_limit())

    # 3.5 精确命中提升（词元全命中 → 提到稠密噪声之上；描述性查询不受影响）
    raw_hits = _boost_exact_matches(rewritten, raw_hits)

    # 3.6 类目软路由原型（默认 hard 不执行；`RAG_CLASS_ROUTING_MODE=soft` 才生效）
    if routing_mode == "soft" and class_filter and raw_hits:
        raw_hits = _apply_class_soft_boost(raw_hits, class_filter)

    # 4. 溯源组装（RET-016：每条结果可解释命中字段）
    #    2026-10-30（P2 C-5）：按窗口取（offset>0 时要连前面几页的候选一起组装才能切片）
    hits = _assemble_hits(raw_hits, window, db, user_id)
    # B6 保险箱（四路审判 P0）：锁住的内容不得出现在任何检索结果——用户端与
    # Agent 端共用 rag_search，这一处即覆盖两条入口；放在 total 计算之前，
    # 保证分页总数也不泄露被锁内容的存在。
    if db is not None and user_id:
        from app.infra.vault import DbVaultAdapter
        vaulted = DbVaultAdapter(db).locked_ids(user_id)
        if vaulted:
            hits = [h for h in hits if str(getattr(h, "content_id", "")) not in vaulted]
    if filters.get("person_id"):
        hits = _filter_hits_by_person(hits, db, user_id, str(filters["person_id"]))

    # 4.1 R-1 拒答地板（2026-10-09）：召回层稠密相似度低于地板的命中整条剔除；
    #     全部低于地板 → 空结果，即「答不出来就不答」。门禁 negative_error_rate ≤0.05。
    #     这是召回层闸门，位置刻意选在 rerank 之前：既省掉注定被丢弃候选的重排开销，
    #     也避免「LLM 精排绝不增删候选」把该拒的候选又救回来。
    #     默认 0.0 = 关闭（保持改动前行为）；标定口径见 config.retrieval_min_dense_score。
    #     注意判据用 trace["dense_score"]（稠密余弦），**不是** h.score（RRF 融合分，
    #     量级 ~0.016 且只反映名次，与相关性无关，不能用来设阈值）。
    if settings.retrieval_min_dense_score > 0 and hits:
        floor = settings.retrieval_min_dense_score
        # 2026-10-31：原写法 `h.trace.get(...)` 假定 trace 是 dict，而生产里是模型对象
        # ⇒ 一开地板就 AttributeError。统一走 `_trace_num`（两种形态都兼容）。
        # 2026-11-01 走查标定：`sparse_score > 0` 当救援条件不可用——BGE-M3 稀疏塔对
        # 任意 query 都会产出非零 IDF 权重（负样本噪声分 0.0001~0.0005，真命中
        # 0.17~0.23，差约 400 倍），"非零"≠"相关"。改用真实阈值 0.01（sparse_floor），
        # 与 config 注释「sparse_score>0 直接保留」的意图一致，只是判得准一点。
        sparse_floor = getattr(settings, "retrieval_min_sparse_score", 0.01)

        def _is_pg_exact(h) -> bool:
            """PG 精确通道命中判定（trace.matched 含 "pg"）"""
            matched = (
                h.trace.get("matched")
                if isinstance(h.trace, dict)
                else getattr(h.trace, "matched", None)
            ) or []
            return "pg" in matched

        kept = [
            h for h in hits
            # PG 精确通道豁免（2026-11-01 回归修复）：exact 命中的 dense/sparse 双 0
            # 是通道属性而非不相关——上一轮地板误杀了字面命中（搜
            # "deletemark-1101-test" 命中不了同名内容）。
            if _is_pg_exact(h)
            or _trace_num(h.trace, "exact_score") > 0
            or _trace_num(h.trace, "dense_score") >= floor
            or _trace_num(h.trace, "sparse_score") >= sparse_floor
        ]
        if len(kept) != len(hits):
            logger.info("R-1 拒答地板 %.3f（sparse≥%.2f 救援）：%d → %d 条", floor, sparse_floor, len(hits), len(kept))
        hits = kept

    latency_ms = int((time.perf_counter() - start) * 1000)

    # 4.5 双层 Rerank 第一层（bge-reranker 粗排 + 低相关过滤；
    #      候选无 text/模型未就绪 → 原序）
    # 2026-08-25 RAG 审查：默认关闭（CPU ~850ms/对，50 候选 ~40s 超 P95<3s 门禁；
    # 且只重排候选集内文档，描述性查询失效根因在召回层）。
    # Wave2-F（2026-08-26）：rerank_auto_enable=True 且 GPU/模型就绪 → 自动启用
    # （rerank_auto_enabled() 内已含 settings.rerank_enabled 显式优先）。
    if rerank_auto_enabled() and hits:
        cands = [
            {"id": h.content_id, "text": h.text or "", "score": h.score, "hit": h}
            for h in hits[: settings.rerank_max_candidates]
        ]
        hits = [c["hit"] for c in rerank(rewritten, cands, min_score=settings.rerank_min_score)][:window]

    # 4.5b 双层 Rerank 第二层（LLM 精排，Wave2-F 2026-08-26，B2-1 Ilya 方案）：
    #   bge 粗排 top-50→top-10（rerank_llm_candidates）→ qwen-flash 判"能否回答"
    #   → top-5（rerank_llm_top_k）。
    #   门禁：llm_rerank 内部自门控——无 key / mock / 开关关 / 解析失败 → 原序返回，
    #   精排只改变 top 顺序、绝不增删候选（防把召回有效结果挡掉）。
    #   精排判定经 base.chat_text（qwen-flash），走 llm_ops 包，不直接触碰 dashscope。
    if hits:
        from app.services.llm_ops.rerank import llm_rerank

        llm_cands = [
            {"id": h.content_id, "text": h.text or "", "score": h.score, "hit": h}
            for h in hits[: settings.rerank_llm_candidates]
        ]
        # 2026-10-30（P2 C-5）：top_k 至少要覆盖窗口，否则 offset>0 时精排只回 top_k 条、
        # 后面的页直接没候选（分页在开启精排时才坏，最难在测试里撞到）。
        llm_reranked = llm_rerank(
            rewritten, llm_cands, top_k=max(settings.rerank_llm_top_k, window)
        )
        # 仅当 LLM 真实判定过（带 rerank_reason）才替换排序；mock/无 key 原序不动候选集
        judged = {c["id"]: c.get("rerank_reason") for c in llm_reranked if "rerank_reason" in c}
        if judged and llm_reranked:
            hits = []
            for c in llm_reranked[:window]:
                h = c["hit"]
                if h.content_id in judged:
                    h.trace["llm_rerank_reason"] = judged[h.content_id]
                # answerability 三态：True/False = LLM 明确判过；None = 未判定（mock/解析失败）
                h.trace["llm_answerable"] = c.get("answerable")
                hits.append(h)

    # 4.5c answerability 拒答（2026-10-23）：精排判过且【全部】不可回答 → 返回空。
    #      默认关闭；前提是真实 LLM + 真实负样本验收，理由见 config.answerability_reject_enabled。
    if settings.answerability_reject_enabled:
        hits = _apply_answerability_gate(hits)

    # 4.5d 相关性门槛：**复用 4.1 的 `retrieval_min_dense_score`**（已在本文件上半段生效）。
    # 2026-10-31 走查：我一开始在这里又写了一套 `search_min_dense_score` 门槛，
    # 属重复实现——项目里早有同款机制，只是默认 0.0 关闭。已删除重复代码，
    # 改为在 config 里把 `retrieval_min_dense_score` 设成 0.55 来启用。
    # 现象与理由：搜 `zzqqxx`（不存在的词）仍返回 10 条「关键词分 0 / 语义分 36~41」，
    # 客户端永远进不到空态；根因是没装 rerank 模型时**完全没有分数过滤**。

    # 4.6 规则级敏感过滤（B5b-1 🟢：摘要/搜索规则级，不过模型；Wave1 AgentC 转交）
    #     命中 reject 类硬规则词的结果直接排除（转述用户内容的最小兜底）。
    if hits:
        try:
            from app.infra.sensitive_words import filter_sensitive_rule

            hits = [h for h in hits if not (h.text and filter_sensitive_rule(h.text))]
        except Exception:  # noqa: BLE001 —— 敏感过滤失败不阻断搜索
            logger.warning("规则级敏感过滤异常，跳过")

    # 4.7 分页切片（2026-10-30 · P2 C-5）：
    #   total = 窗口内**候选池**条数（切片前）；hits = 其中 [offset, offset+limit) 这一段。
    #   has_more 判定用"窗口是否被占满"：占满 ⇒ 后面可能还有；未占满 ⇒ 已到候选池末尾。
    #   （不谎报：占满时报 true 是"可能有"，翻到空页也只是到底了，不会出现"说有更多却
    #   少给了本来存在的候选"——后者才是客户端无法自愈的那种不一致。）
    total = len(hits)
    has_more = total >= window > 0
    if q.offset > 0:
        hits = hits[q.offset : q.offset + q.limit]

    return SearchResult(
        query=q.q,
        rewritten_query=rewritten if rewritten != q.q else None,
        intent=intent,
        hits=hits,
        total=total,
        has_more=has_more,
        latency_ms=latency_ms,
        degraded=degraded,
    )


def _filter_hits_by_person(hits: list[SearchHit], db, user_id: str | None, person_id: str) -> list[SearchHit]:
    """B5-03 post-filter shared by keyword/vector/time channels.

    Qdrant payload has no ``person_ids`` yet; the relation lives in PG
    ``content_persons``. Doing the filter after assembly means every channel is
    covered by one predicate. If the store is unavailable (``db is None``), the
    only honest answer is an empty list — never an unfiltered one.
    """
    if db is None or not user_id:
        return []
    from sqlalchemy import select

    from app.db.models import ContentPerson

    allowed = set(
        db.execute(
            select(ContentPerson.content_id).where(
                ContentPerson.person_id == str(person_id),
                ContentPerson.valid_to.is_(None),
            )
        ).scalars()
    )
    return [hit for hit in hits if str(hit.content_id) in allowed]


# --- L2 SearchPort implementation (L1 domain, slice 9) ------------------- #
class DomainSearchService:
    """L1 implementation of SearchPort — binds the requesting user/session.

    The pure algorithm stays in the module-level ``search()`` above; this class
    is only the L2 seam that fixes user_id (which is not part of SearchQuery)
    and the DB session for the duration of one request.
    """

    def __init__(self, db=None, *, user_id: str, collection: str | None = None) -> None:
        self._db = db
        self._user_id = user_id
        self._collection = collection

    def search(self, query: SearchQuery) -> SearchResult:
        return search(query, db=self._db, user_id=self._user_id, collection=self._collection)
