"""
忆光 - 个人AI记忆助手
帮助用户记录、整理、搜索和管理个人生活碎片
"""

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Annotated, Any

from langchain.agents import create_agent
from langchain.agents.middleware import dynamic_prompt, wrap_model_call, wrap_tool_call
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import MessagesState
from langgraph.graph.message import add_messages

from agents import metrics, run_budget
from agents.prompt_layers import PromptAssembler, PromptPersonaView

# P-06（2026-12-02）：prompt 各来源的指纹（sp / 角色卡 / 技能 / 工具描述）。
# 本模块**不能**被 prompt_manifest 顶层 import（那会成环）：它对 `_prompt_state` /
# `_TOOL_LIST` 一律走函数内延迟导入，这里顶层导入是安全的。
from agents.prompt_manifest import safe_fingerprints
from agents.skills import read_skill, reset_read_skills
from agents.sp_loader import SpBudgetError, hub_prompt, load_sp, sp_mtime

# 唯一模型出口（设计 v2 §3.5）：`build_model()` 按 AGENT_LLM_BACKEND 决定走
# Lingqu 网关还是 direct 备用通道。此处不再直接构造任何直连客户端。
from lingqu_chat_model import active_model_info, build_model, reset_gateway_cache
from storage.memory.memory_saver import get_memory_saver

# 工具导入
from tools.event_tools import list_recent_events
from tools.favorite_tools import search_favorites
from tools.file_tools import find_file
from tools.memory_tools import (
    delete_memory,
    get_knowledge_summary,
    get_memory_stats,
    get_recent_memories,
    save_knowledge_collection,
    save_memory,
    search_knowledge_collections,
    search_memories,
    update_memory_summary,
)
from tools.person_tools import list_persons, record_person
from tools.url_fetch_tools import (
    delete_knowledge_collection,
    export_knowledge_collections,
    fetch_url_content,
    link_memory_to_collection,
)
from utils.output_validator import run_agent_with_validation
from utils.reply_delivery import reply_format, structured_reply
from yishu.context import request_context

# config.tools 仅作参考清单，运行时唯一真源是 _TOOL_LIST()；此处只读取 sp。
LLM_CONFIG = "config/agent_llm_config.json"

# 1200 条消息 ≈ 120 轮（每轮约 10 条；**不是 600 轮**，旧注释写错）。
# 原 40 条是滑动窗口 add_messages(old,new)[-MAX_MESSAGES:]，不是压缩；模型
# context_window=1,000,000，调大只为让"系统代发的隐藏消息 + 完整来龙去脉"进上下文。
# ⚠️ 存量用户已被截掉的历史不可恢复；1200 条 checkpoint 序列化/PostgresSaver 锁持有
# 成本本期只做了本地 mock state 基准（见 backend/tests/care/test_dispatcher.py 注释），
# 未宣称生产性能结论——上线前仍需真机压测。
MAX_MESSAGES = 1200

#: 单次工具执行的硬上限（秒）。工具自己有 HTTP 超时（后端默认 6s），这里是
#: 兜底：防止某个没设超时的工具把整轮预算吃光。业界口径是
#: per-tool timeout ≤ 剩余 run deadline，且要给收尾留余量。
TOOL_TIMEOUT_S = float(os.getenv("AGENT_TOOL_TIMEOUT_S", "20") or 20)
#: 剩余预算低于这个值就不再执行新工具（只够说话了）
MIN_TOOL_BUDGET_S = 2.0

logger = logging.getLogger("yishu.agent.core")

# 单例 agent 缓存（2026-10-04 性能优化）：原先每次请求都重建模型客户端与
# checkpointer 连接，连接池无法复用。缓存键 = system prompt 文件的 mtime，
# 改prompt 会自动失效重建。
_AGENT_CACHE: dict[str, dict] = {}  # 灰度组 → {key, agent}；A/B 各自一份 prompt
# 无工具 agent（仅供输出校验的重试轮使用，见 build_agent_no_tools）。
# 与 _AGENT_CACHE 一样带 sp 文件 mtime 守卫——否则改 sp 后重试轮仍用旧 prompt。
_AGENT_NO_TOOLS: dict | None = None
# 装配器无状态，单例复用即可；它不接收任何审计字段，天然线程安全。
_ASSEMBLER = PromptAssembler()


# 截断日志的节流：窗口一满，之后每轮都会截，不做节流会把日志刷爆
_TRUNC_LOGGED_AT = 0.0
_TRUNC_LOG_INTERVAL_S = 300.0


def _windowed_messages(old, new):
    """滑动窗口：只保留最近 MAX_MESSAGES 条消息。

    2026-12-01：原来截断是**无声的**——历史被丢，用户只觉得"它忘了"，
    日志里一个字都没有，没法判断是模型记性差还是我们丢了。
    现在一旦发生截断就记一条 `context_window_truncated`（5 分钟最多一条），
    带上丢了多少、还剩多少、总量多少。

    为什么这件事在"单会话"模型下更要紧：一个用户只有一段会话，
    轮数只增不减，按实测节奏（每轮约 10 条消息）**约 120 轮就会开始丢开头**。
    压缩（另立任务）之前，至少要让"开始丢"这件事可观测。
    """
    global _TRUNC_LOGGED_AT
    merged = add_messages(old, new)
    if len(merged) <= MAX_MESSAGES:
        return merged  # type: ignore[return-value]

    # 2026-12-02（对照业界后修）：原来直接 `[-MAX_MESSAGES:]`，可能把
    # "assistant 发 tool_calls" 与 "tool 回执" 从中间切断，留下：
    #   · 开头是孤儿 ToolMessage（没有对应 tool_call）
    #   · 末尾悬空 tool_call（缺回执）
    # 两种形状都会让下一次请求 400 或让模型误读。改法：**切在真正的用户消息边界**，
    # 并在最前面放一条系统提示，让模型知道"更早的对话不在上下文里"。
    start = len(merged) - MAX_MESSAGES
    cut = start
    for idx in range(start, len(merged)):
        msg = merged[idx]
        if isinstance(msg, HumanMessage) and "[校验反馈]" not in str(msg.content or ""):
            cut = idx
            break
    kept = list(merged[cut:])
    dropped = cut
    kept.insert(
        0,
        SystemMessage(
            content=(
                "【系统】更早的对话已不在本轮上下文里（应用侧仍保留原文）。不要假装记得没出现过的细节；需要就查。"
            ),
            id="context-truncation-marker",
        ),
    )
    merged = kept
    now = time.monotonic()
    if now - _TRUNC_LOGGED_AT >= _TRUNC_LOG_INTERVAL_S:
        _TRUNC_LOGGED_AT = now
        from yishu.observability import log_event

        log_event(
            "context_window_truncated",
            level=logging.WARNING,
            dropped=dropped,
            kept=len(merged),
            total=len(merged) - 1 + dropped,  # -1 = 刚插入的截断提示
        )
    try:
        from agents import metrics as _metrics

        _metrics.observe_truncation(dropped)
    except Exception:  # noqa: BLE001 —— 指标不能打断对话
        pass
    return merged  # type: ignore[return-value]


class AgentState(MessagesState):
    messages: Annotated[list[AnyMessage], _windowed_messages]


def _business_failure_kind(text: str) -> str:
    """HTTP 200 但业务失败：`success=false` 或 `status ∈ {rejected,error,failed}`。

    2026-12-02（H-06 调研）：这类失败原来被当成"成功回执"，于是
    "回复说存好了 + 工具其实拒绝了"这条链路**谁都发现不了**。
    只认这三种明确形状，`status="empty"` 是正常空结果，不算失败。
    """
    blob = (text or "").strip()
    if not blob.startswith("{"):
        return ""
    try:
        data = json.loads(blob)
    except (ValueError, TypeError):
        return ""
    if not isinstance(data, dict):
        return ""
    status = str(data.get("status") or "").strip().lower()
    if data.get("success") is False or status in {"rejected", "error", "failed"}:
        return run_budget.classify_failure(blob)
    return ""


@wrap_model_call
def wrapup_when_budget_spent(request, handler):
    """预算用尽 → 把这一轮切成"只说话、不许再调工具"的收尾轮。

    为什么必须在这一层做（2026-12-02 对照业界）：
      ① 墙钟只在工具执行前判是**假超时**——模型连续两次慢调用根本不经过工具层；
         业界的 run-level deadline 要在模型调用边界也判一次。
      ② 预算耗尽后模型仍会提议工具，全被中间件挡掉，白烧轮次；OpenAI/Anthropic
         的对应做法是最后一次调用给 `tool_choice="none"`，让模型只能产出正文。
         我们等价地用 LangChain 的 `ModelRequest.override(tool_choice="none")`。

    影子模式（enforce=False）不改变行为，只记录，避免 A 组被悄悄降级。
    """
    budget = run_budget.current()
    if budget is None:
        return handler(request)
    spent = budget.note_model_call()

    # 把**剩余预算**绑成这次模型调用的超时：没有它，一次调用可以吃掉整个 run 预算
    # （模型默认 30s，而 run 只有 60s）。这是"deadline 单调递减"落地的最后一层。
    remaining = budget.remaining_s()
    if budget.enforce and remaining > 0:
        try:
            from lingqu_chat_model import backend_name

            if backend_name() == "lingqu":
                settings = dict(getattr(request, "model_settings", None) or {})
                settings["timeout"] = max(5.0, min(30.0, remaining))
                request = request.override(model_settings=settings)
        except Exception:  # noqa: BLE001 —— 绑不上超时不影响出话
            pass

    if spent and budget.enforce:
        if not budget.wrapup:
            budget.wrapup = True
            from yishu.observability import log_event

            log_event(
                "budget_wrapup",
                level=logging.WARNING,
                model_calls=budget.model_calls,
                reason=budget.stop_reason[:60],
            )
        request = request.override(tool_choice="none")
    return handler(request)


@wrap_tool_call
def handle_tool_errors(request, handler):
    """处理工具执行错误，返回友好的错误消息。

    2026-10-04：此处原先**零日志**。工具失败被转成 ToolMessage 后，LLM 只看到
    「操作遇到问题」，不知道发生了什么，于是反复重试**同一个**工具——实测单轮
    `save_memory` 被调 16 次、耗时 32s、输入 token 涨到 13K、最后撞递归上限。
    记 tool 名 + 异常类型是定位这类循环的唯一线索。

    2026-10-05：补**成功路径**埋点。此前只有 `tool_error`，于是"模型到底调了
    几次工具、哪一次开始重复"在日志里完全不可见——排查 GraphRecursionError
    时只能靠 validator 的事后判定反推。工具名/耗时/结果是这类循环的直接证据。
    """
    tool_name = "unknown"
    try:
        tool_name = (request.tool_call or {}).get("name", "unknown")
    except Exception:  # noqa: BLE001,S110 —— 取名字失败不能连带影响主流程
        pass

    # ── H-01：执行**之前**判预算 ────────────────────────────────
    # 等花完了再停，等于把半句话留给用户；所以先看还能不能调。
    b = run_budget.current()
    _args_now = (request.tool_call or {}).get("args") or {}
    if b is not None:
        blocked = b.check(tool_name, _args_now)
        if blocked:
            from yishu.observability import log_event

            log_event("tool_blocked_by_budget", level=logging.WARNING, tool=tool_name, reason=blocked[:60])
            return ToolMessage(content=blocked, tool_call_id=request.tool_call["id"])

    started = time.perf_counter()
    try:
        # H-07 对齐业界：读类工具遇瞬时错误**自动退避重试**；写类绝不重试；
        # 连续失败打开熔断。原来是直接抛给模型，等于让最不会等的那一方来决定要不要等。
        from agents.resilience import READ_TOOLS, CircuitOpen, call as retry_call

        # 工具级 deadline：run 剩余时间就是它的上界；不够 2 秒就别开新动作，
        # 直接进入收尾（否则用户会等到一句迟到的失败）。
        remaining = b.remaining_s() if b is not None else None
        if b is not None and b.enforce and remaining is not None and remaining < MIN_TOOL_BUDGET_S:
            b.stop_reason = (
                f"时间只剩不到 {int(MIN_TOOL_BUDGET_S)} 秒了，别再调工具；用已有信息把话说完，没做完就直说。"
            )
            return ToolMessage(
                content=b.stop_reason,
                tool_call_id=request.tool_call["id"],
                status="error",
                additional_kwargs={"tool_failed": True, "failure_kind": run_budget.FAIL_TRANSIENT},
                name=tool_name,
            )
        tool_timeout = TOOL_TIMEOUT_S
        if remaining is not None:
            tool_timeout = max(1.0, min(TOOL_TIMEOUT_S, remaining - 1.0))
        try:
            result, _attempts, _err = retry_call(
                tool_name,
                handler,
                request,
                retryable=tool_name in READ_TOOLS,
                timeout_s=tool_timeout,
            )
        except CircuitOpen:
            from yishu.observability import log_event as _le

            _le("tool_circuit_blocked", level=logging.WARNING, tool=tool_name)
            return ToolMessage(
                content=f"{tool_name} 刚才连续失败，已暂停调用。先把能说的说完；要再试就等一会儿，别一直撞它。",
                tool_call_id=request.tool_call["id"],
                status="error",
                additional_kwargs={"tool_failed": True, "failure_kind": run_budget.FAIL_TRANSIENT},
                name=tool_name,
            )
    except Exception as e:  # noqa: BLE001 —— 兜底转消息，故意的宽 catch
        from yishu.observability import log_event

        log_event(
            "tool_error",
            level=logging.WARNING,
            tool=tool_name,
            exc_type=type(e).__name__,
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=str(e)[:150],
        )
        return ToolMessage(
            # ⚠️ 2026-10-05 安全加固：原先回显 `str(e)`。异常原文里可能有数据库 DSN
            # （含密码）、服务器绝对路径、SQL 片段；而**工具结果会进 LLM 上下文**，
            # 模型完全可能把它复述给用户 —— 那等于绕过了 `/v1/chat` 刚做好的
            # "异常原文只进日志不进响应"。两处口径必须一致。
            # 2026-12-02：不是"只给类型名"，而是**清洗后的诊断**——Anthropic 工具文档
            # 要求错误信息说明出了什么事、下一步试什么，只给类型名模型无法自我纠正。
            # 清洗规则见 `run_budget.error_detail`（只抽类名/HTTP 状态/字段名，不搬原文）。
            content=run_budget.failure_reply(
                run_budget.classify_failure(str(e)[:200], type(e).__name__),
                tool_name,
                type(e).__name__,
                raw=str(e)[:300],
            ),
            tool_call_id=request.tool_call["id"],
            status="error",
            additional_kwargs={
                "tool_failed": True,
                "failure_kind": run_budget.classify_failure(str(e)[:200], type(e).__name__),
            },
            name=tool_name,
        )

    from yishu.observability import log_event

    # 结果只记长度与"是否被判为重复"，**不记内容**（记忆正文属隐私，纪律同 observability 模块）。
    # arg_keys/args_len 记的是**参数名与总长度**——用于区分"工具没执行"与
    # "执行了但参数被中途截断"，同样不泄露参数值。
    _args = (request.tool_call or {}).get("args") or {}
    result_text = str(result)
    # ⚠️ 2026-10-05 关键发现：`handler(request)` **不会**因为工具抛异常而抛出去——
    # LangChain 在更内层就把异常格式化成了 `ToolMessage("Error invoking tool ...")`。
    # 于是上面那个 `except Exception` + `tool_error` 埋点**是死代码**（一次都没触发过），
    # 工具失败在日志里完全不可见，只表现为 LLM 反复重试直到撞递归上限。
    #
    # 2026-12-02：识别方式改为**先看结构化信号**（LangChain 的标准是
    # `ToolMessage.status="error"`，等价于 Anthropic 的 `is_error`），文本匹配只作
    # 旧数据兼容。原来只靠 `"Error invoking tool" in text` 猜，措辞一变就失明。
    _failure_flag = bool((getattr(result, "additional_kwargs", None) or {}).get("tool_failed"))
    _content_text = str(getattr(result, "content", result) or "")
    _biz_kind = "" if _failure_flag else _business_failure_kind(_content_text)
    is_error = (
        getattr(result, "status", "") == "error"
        or _failure_flag
        or bool(_biz_kind)
        or "Error invoking tool" in result_text
        or "[工具失败]" in result_text
        or "操作遇到问题" in result_text
    )
    if b is not None:
        b.record(tool_name)
        _loop = b.record_result(tool_name, result_text)
        if _loop:
            log_event("tool_near_loop", level=logging.WARNING, tool=tool_name)

    # ── H-07：失败分四类，回灌的话术跟着变 ─────────────────────
    # 原来一律回「请检查入参后重试」：参数错、没权限、网络抖、真出故障
    # 收到同一句话，模型只能瞎试，用户听到的永远是"服务不可用"。
    failure_kind = ""
    if is_error:
        failure_kind = _biz_kind or run_budget.classify_failure(result_text)
        if b is not None:
            b.record_failure(failure_kind)
        metrics.observe_failure(failure_kind)
        result = ToolMessage(
            # 这里没有异常对象（是 LangChain 把异常格式化成 ToolMessage 后返回的），
            # 异常类型从正文里抽；抽不到也不影响"kind + 下一步"。
            content=run_budget.failure_reply(failure_kind, tool_name, raw=result_text),
            tool_call_id=getattr(result, "tool_call_id", None) or request.tool_call["id"],
            # 结构化标记（两处都有，各有用途）：
            #   status="error" 是 LangChain/Anthropic 的标准信号，供框架与下游读；
            #   additional_kwargs 便于序列化后仍可判定（checkpoint 里只保留 dict）。
            status="error",
            additional_kwargs={"tool_failed": True, "failure_kind": failure_kind},
            name=tool_name,
        )
        result_text = str(result)

    log_event(
        "tool_failed" if is_error else "tool_done",
        level=logging.ERROR if is_error else logging.INFO,
        tool=tool_name,
        latency_ms=int((time.perf_counter() - started) * 1000),
        result_len=len(result_text),
        arg_keys=",".join(sorted(_args)) if isinstance(_args, dict) else "?",
        args_len=len(str(_args)),
        # 错误摘要截到 200 字：足够看出"哪类错"（参数校验/DB/权限），又不至于把
        # 整段入参回显进日志。
        err_head=result_text[-200:].replace("\n", " ") if is_error else "",
        failure_kind=failure_kind,
        # H-08 判定为不需要（审计 B2）：原"落盘留档"默认关闭且不截断上下文，
        # 属于"没人读的死代码 + 明文隐私面"。这里只留一行"结果多大"，够排障。
        large_result=(len(result_text) > 800),
        # 默认空。排查"工具到底返回了什么"时才设 AGENT_DEBUG_TOOL_RESULT=1——
        # 隐私纪律要求默认不落内容，但这一个开关的缺失曾让"空 ToolMessage"
        # 这类事实无法确认，只能靠 result_len 反推。
        preview=(result_text[:400] if os.getenv("AGENT_DEBUG_TOOL_RESULT") == "1" else ""),
    )
    return result


def _TOOL_LIST() -> list:
    """Agent 可用工具的**单一真源**（2026-10-06）。

    为什么要单独一个函数：`build_agent` 与 `agent_runtime_summary`（/health 与
    启动日志用）都要知道工具集。此前列表内联在 build_agent 里、摘掉一个工具后
    summary 里硬编码的 `13` 就与真实对不上——运维按启动日志排查时会被误导。
    单一真源 + `len()` 取数，两处永远一致。

    **2026-11-28 更新**：`export_knowledge_collections` 已改走 backend
    `/api/v1/contents/agent/export` 重查 + 签名（Coze 依赖已移除），并按用户
    拍板重新纳入本清单（15→16）。sp 已同步宣传导出路由，避免"宣传了但模型
    调不到"的缺口。历史背景：2026-10-06 曾因 Coze 依赖必然失败而摘除；该
    根因已随 C2 契约改造消失。

    **2026-12-01 更新（16→18）**：补两个能力缺口——`search_favorites`（搜 App 侧
    `contents.extra.favorite_at` 收藏，与 knowledge_collections 是两个域）与
    `list_recent_events`（把 event_id 暴露给 agent，回答"上次那趟旅行"）。
    两工具插在 find_file 之后、person 两工具之前，保持「新增工具在末尾」的
    历史顺序断言只落在 person 两工具上。
    """
    return [
        # ── 记忆域（设计内：F1/F2 的对话侧承载）──
        save_memory,
        search_memories,
        get_recent_memories,
        get_memory_stats,
        update_memory_summary,
        delete_memory,
        # ── 知识收藏域（Coze 原生能力，设计外；本轮保留但 prompt 不再承诺导出）──
        save_knowledge_collection,
        search_knowledge_collections,
        get_knowledge_summary,
        delete_knowledge_collection,
        link_memory_to_collection,
        # ── 导出收藏（C2：backend 按 user 重查拼 Markdown 并签 URL）──
        export_knowledge_collections,
        # ── 链接抓取（自建 yishu/fetch，含 SSRF 防护）──
        fetch_url_content,
        # ── 找回原件（D1，2026-11-27）：只回卡片元数据，不读文件字节进上下文 ──
        find_file,
        # ── #50 App 收藏检索（2026-12-01）：contents.extra.favorite_at，≠ knowledge_collections ──
        search_favorites,
        # ── #20 事件定位（2026-12-01）：只回 event_id/标题/时间/条数，供"上次那趟旅行" ──
        list_recent_events,
        # ── 人际关系（第25项新增；英文工具名 + 中文参数值，写前由 sp 复述确认）──
        list_persons,
        record_person,
    ]


# ── 按请求注入的角色卡 / 回应说明（T26 → 设计 v2 M3）─────────────────────
# 固定底稿永远是 config/agent_llm_config.json 的 `sp`；人格片整块前置，
# 其余每请求字段按 prompt_layers 的层序装配。注入字段取自 request_context，
# ContextVar 保证同进程两个用户互不串味；audit 字段没有装配器入参。


def _prompt_state(variant: str = "B") -> tuple[str, tuple[float, float | str], str]:
    """当前生效的基座 prompt + 缓存键 + 来源。

    `AGENT_PROMPT_FILE`（可选）：指向一个纯文本 prompt 文件。设了就用它，
    **不设则行为与原来逐字一致**。这是 prompt 的灰度/回滚通道：
    路径在部署时固定，之后改文件内容即可生效（按 mtime 失效），不用重建镜像；
    要回滚就改回旧内容或删掉文件。
    """
    config_path = Path(__file__).resolve().parents[2] / LLM_CONFIG
    config_mtime = config_path.stat().st_mtime if config_path.exists() else 0.0
    hub = os.getenv(f"AGENT_LANGSMITH_PROMPT_{variant}")
    if hub:
        text, revision = hub_prompt(hub)
        return text, (config_mtime, revision), "langsmith:" + revision
    # B 组可以单独指一份 prompt 文件（灰度）；A 组永远走 base。
    # 只设 AGENT_PROMPT_FILE 时两组同文——那是"热替换"，不是灰度。
    override = ""
    if variant == "B":
        override = (os.getenv("AGENT_PROMPT_FILE_B") or "").strip()
    override = override or (os.getenv("AGENT_PROMPT_FILE") or "").strip()
    if override:
        path = Path(override)
        try:
            text = path.read_text(encoding="utf-8")
            if text.strip():
                return text, (config_mtime, path.stat().st_mtime), f"file:{path.name}"
        except OSError:
            pass
    # 只有“默认配置 + 没有显式 override”才走 8 块；测试/灰度把 LLM_CONFIG
    # 指到临时文件时，仍按旧语义回落 JSON，避免测试被真实 sp 污染。
    default_config = Path(__file__).resolve().parents[2] / "config" / "agent_llm_config.json"
    if not override and config_path.resolve() == default_config.resolve():
        try:
            text = load_sp()
            if text.strip():
                return text, (config_mtime, sp_mtime()), "blocks"
        except (OSError, ValueError, SpBudgetError):
            pass
    try:
        with open(config_path, encoding="utf-8") as f:
            return str(json.load(f).get("sp") or ""), (config_mtime, 0.0), "config"
    except (OSError, ValueError):
        return "", (config_mtime, 0.0), "empty"


def _base_prompt() -> str:
    """Fixed system prompt; only used if middleware sees no base."""
    return _prompt_state()[0]


def _manifest_fp(variant: str = "B") -> str:
    """当前 prompt 组合（sp + 角色卡 + 技能 + 工具描述）的短指纹（P-06）。

    `sp_fp` 只能回答"基座文本变没变"；改了角色卡或技能，`sp_fp` 一动不动。
    本指纹把它们合到一起，让"这一轮是哪版 prompt"在一条日志内可答。

    永不抛异常：指纹是诊断信息，算不出来就该显示为空，不能变成建 agent 的故障源。
    """
    try:
        return str(safe_fingerprints(variant).get("manifest_fp") or "")
    except Exception:  # noqa: BLE001 —— 兜底：safe_fingerprints 本身已兜底
        return ""


def _care_context_from_ctx(ctx: Any) -> dict | None:
    """把 chat_service._chat_context 写入的三个 extra 键收成装配器入参。

    只有 care_observation=true 才生成非空上下文——普通对话连空 dict 都不传，
    从源头保证 prompt 与改造前逐字一致。
    """
    if ctx is None or not ctx.get("care_observation"):
        return None
    return {
        "care_observation": True,
        "crisis_level": ctx.get("crisis_level"),
        "cadence_tier": ctx.get("cadence_tier"),
    }


def _assemble_prompt(
    base: str,
    persona: Any,
    response_brief: Any,
    care_context: Any = None,
    *,
    environment: Any = None,
    memory_snapshot: Any = None,
    kin_terms: Any = None,
    tool_registry: Any = None,
    skill_catalog: Any = None,
    mcp_instructions: Any = None,
) -> str:
    """真实装配入口（可被单测直接调用）：只接渲染字段，不接触审计字段。

    第 6 项：`care_context` 来自 `ctx.extra` 的 care_observation/crisis_level/
    cadence_tier（chat_service._chat_context 写入），走装配器第 4.3 位渲染。
    动态层：environment / memory_snapshot / tool_registry / skill_catalog /
    mcp_instructions 都从本轮 ctx 取；缺省不渲染，旧调用方输出不变。
    """
    view = PromptPersonaView.from_mapping(persona)
    return _ASSEMBLER.assemble(
        base,
        view,
        persona.get("relationship_note") if isinstance(persona, dict) else None,
        persona.get("profile_digest") if isinstance(persona, dict) else None,
        response_brief,
        care_context,
        environment=environment,
        memory_snapshot=memory_snapshot,
        kin_terms=kin_terms,
        tool_registry=tool_registry,
        skill_catalog=skill_catalog,
        mcp_instructions=mcp_instructions,
    )


@dynamic_prompt
def inject_turn_context(request) -> str:
    """按 §1 层序装配：在场的人 → 界线/行为/知识 → 画像 → 关系 → 七段 → 声明。

    设计 v2 M3：这里不再做 `f"{base}{injection}"` 纯追加，而是把人格片放在
    **第 1 段整块**；role_id/version/message_id 没有入参，装配后 fail-closed 断言。
    """
    base = request.system_prompt or _base_prompt()
    ctx = request_context.get()
    return _assemble_prompt(
        base,
        ctx.get("persona") if ctx else None,
        ctx.get("response_brief") if ctx else None,
        _care_context_from_ctx(ctx),
        environment=ctx.get("environment") if ctx else None,
        memory_snapshot=ctx.get("memory_snapshot") if ctx else None,
        kin_terms=ctx.get("kin_terms") if ctx else None,
        tool_registry=ctx.get("tool_registry") if ctx else None,
        skill_catalog=ctx.get("skill_catalog") if ctx else None,
        mcp_instructions=ctx.get("mcp_instructions") if ctx else None,
    )


def build_agent(ctx=None):
    """构建忆光记忆助手 Agent（模型出口统一经 ``build_model()``）。

    与上游的差异（2026-09-23 → 2026-11-25）：
      · 模型不再走 Coze 网关；默认经 Lingqu 单一出口（``lingqu_chat_model.build_model``）。
        ``AGENT_LLM_BACKEND=direct`` 时才走 ``src/llm_provider.py`` 备用通道。
      · **修正上游 bug**：上游读 `cfg['config'].get('thinking')`，而配置文件的键是
        `thinking_type` ⇒ `.get()` 恒取默认 `'disabled'`，**推理一直是关的**；真实参数名是
        `extra_body.enable_thinking`（官方示例写法，已在 llm_provider 中落地并实测返回
        `reasoning_content`）。
      · `config/agent_llm_config.json` 仍作**system prompt（sp）的唯一真源**（V3 标签体系 SOP
        长文）；其 `model` / 采样参数改由环境变量承载（见 `.env.example`）。
      · 配置路径不再依赖 `COZE_WORKSPACE_PATH`，改为相对本文件解析（仓库内自洽）。

    2026-10-04 性能：**单例复用**。原实现每请求都重读配置 JSON + 新建直连模型客户端
    （新连接池 ⇒ TLS 握手与连接建立无法复用）。现在按「system prompt 文件 mtime」
    作为缓存键——改了 prompt 会自动失效重建，改了采样参数则需显式
    `reset_agent_cache()`（因为 `load_llm_settings` 自己带 lru_cache）。
    """
    global _AGENT_CACHE  # noqa: PLW0603 —— 缓存原地重置是既有设计（存量违规收敛）
    variant = run_budget.current().variant if run_budget.current() else "B"
    prompt, cache_key, prompt_source = _prompt_state(variant)

    cached = _AGENT_CACHE.get(variant)
    if cached is not None and cached.get("key") == cache_key:
        return cached["agent"]

    started = time.perf_counter()
    llm = build_model()

    tools = _TOOL_LIST()

    agent = create_agent(
        model=llm,
        system_prompt=prompt,
        tools=[*tools, read_skill],  # skill 读取工具不入 _TOOL_LIST / parity
        middleware=[wrapup_when_budget_spent, handle_tool_errors, inject_turn_context, structured_reply],
        checkpointer=get_memory_saver(),
        state_schema=AgentState,
    )

    _AGENT_CACHE[variant] = {"key": cache_key, "agent": agent}
    from yishu.observability import log_event

    log_event(
        "agent_built",
        tool_count=len(tools),
        build_ms=int((time.perf_counter() - started) * 1000),
        cached=False,
        # 字段名不能带 "prompt"：observability 的敏感词门禁会拒（真实踩过）
        sp_source=prompt_source,
        sp_fp=hashlib.sha1(prompt.encode("utf-8", "ignore")).hexdigest()[:12],
        # P-06：sp 之外的来源（角色卡/技能/工具描述）变了，sp_fp 看不出来，
        # 只有 manifest_fp 会动。两者一起记，"这轮哪版 prompt"才能在日志里分辨。
        manifest_fp=_manifest_fp(variant),
        **active_model_info(),
    )
    return agent


def reset_agent_cache() -> None:
    """显式清空 agent 单例（改了 LLM 采样参数/env 后调用）。

    `build_chat_model` 自身带 lru_cache，只清 agent 不够——模型客户端也要重建。
    """
    global _AGENT_CACHE  # noqa: PLW0603 —— 缓存原地重置是既有设计（存量违规收敛）
    global _AGENT_NO_TOOLS  # noqa: PLW0603 —— 同上，存量缓存重置口径
    _AGENT_CACHE.clear()
    # 无工具重试 agent 也缓存了模型；切 AGENT_LLM_BACKEND 时两个都必须重建，
    # 否则重试轮仍走旧出口，破坏"一次请求只有一个出口"。
    _AGENT_NO_TOOLS = None
    from agents.prompt_manifest import reset_manifest_cache

    reset_manifest_cache()
    hub_prompt.cache_clear()
    reset_gateway_cache()
    try:
        from llm_provider import reset_llm_cache

        reset_llm_cache()
    except Exception as exc:  # noqa: BLE001 —— 缓存清理失败不该阻断服务
        logger.warning("清理 LLM 客户端缓存失败: %s", exc)


def build_agent_no_tools(ctx=None):
    """构建**无工具**的 agent（输出校验的重试轮用）。

    2026-10-04：重试轮的目的只是「让 LLM 按反馈重写回复文本」。
    若仍带工具，一次校验失败就会再触发整条工具链——实测第二轮重复调了
    16~28 次工具（写库副作用 + 数十秒）。无工具重试把成本从「一次完整
    agent 循环」降到「一次纯文本生成」，且**副作用归零**。
    """
    global _AGENT_NO_TOOLS  # noqa: PLW0603 —— 同上，存量缓存重置口径
    variant = run_budget.current().variant if run_budget.current() else "B"
    prompt, cache_key, _source = _prompt_state(variant)
    cache_key = (variant, *cache_key)
    cached = _AGENT_NO_TOOLS
    if cached is not None and cached.get("key") == cache_key:
        return cached["agent"]

    agent = create_agent(
        model=build_model(),  # 与 build_agent() 同一个 build_model 出口
        system_prompt=prompt,
        tools=[],  # 关键：无工具（重试轮连 read_skill 也不给）
        # 重试轮无工具（连 read_skill 也不给），技能目录也不再额外注入；
        # PromptAssembler 的 skill_catalog 层仍按 ctx 渲染，调用方不传就不出现。
        middleware=[wrapup_when_budget_spent, handle_tool_errors, inject_turn_context, structured_reply],
        checkpointer=get_memory_saver(),
        state_schema=AgentState,
    )
    _AGENT_NO_TOOLS = {"key": cache_key, "agent": agent}
    from yishu.observability import log_event

    log_event("agent_no_tools_built", cached=False, sp_source=_source)
    logger.info("已构建无工具 agent（仅用于输出校验重试轮）")
    return agent


def agent_runtime_summary() -> dict:
    """运行时摘要（供启动自检日志与 `/health`；只含计数/开关/指纹，不含正文）。

    2026-10-04：`/health` 与启动日志要能看出「这个服务现在到底按什么在跑」——
    工具数、模型、是否走单例、checkpointer 类型，都是排延迟问题时第一时间要看的。

    2026-12-02（P-06）：补上 prompt 各来源的**短指纹**。此前只能回答"两轮装配结果
    是否相同"，答不出"变的是 sp、角色卡、技能还是工具描述"。字段名一律避开
    `prompt` 子串（observability 的敏感词门禁会抛异常，不是静默丢弃）：见
    `agents.prompt_manifest` 模块 docstring。
    """
    summary = {
        # 2026-10-06：改为**实测值**而非硬编码——工具列表一变这里就错
        # （曾因摘掉 export 后仍是 13，启动日志与真实工具数对不上）。
        "tools": len(_TOOL_LIST()),
        "prompt_path": LLM_CONFIG,
        "agent_cached": bool(_AGENT_CACHE),
    }
    # 模型身份以实际构造路径为准（active profile 来自网关，不是 .env 猜测）。
    summary.update(active_model_info())
    # sp_fp / cards_fp / skills_fp / tools_fp / manifest_fp（没有一个字段名含 prompt）
    summary.update(safe_fingerprints())
    return summary


def _prepare_run(user_id: str, ctx):
    """`run_agent` / `run_agent_stream` 的**公共前置**：访问控制 + agent 单例 + 运行配置。

    为什么必须抽出一份（2026-10-09）：两条入口（同步/流式）各写一份的话，
    `user_id` 守卫早晚有一份被改漏——而它是「跨用户串档」的唯一防线
    （缺失时 `save_memory` 写进公共身份、`search_memories` 能搜到别人的记忆）。
    同理 thread_id 派生与悬空 tool_call 修复也必须两处一致。

    返回 `(agent, config)`；调用方只管跑（`invoke` 或 `stream`）。
    """
    from yishu.context import new_context, request_context

    # 2026-10-04 隔离 fail-closed：user_id 为空直接拒绝。
    # 原签名默认值是 "default"，等于「没注入用户就落到共享桶」——
    # 一旦触发，save_memory 写进公共身份、search_memories 能搜到别人的记忆。
    # 这里改为**拒绝执行**，让上层在入口就拿到明确错误，而不是静默串档。
    if not (user_id or "").strip():
        from yishu.observability import log_audit

        log_audit("agent_missing_user_id", method=(ctx.method if ctx else "unknown"))
        raise ValueError("user_id 缺失，拒绝执行（防止跨用户串档）")

    # 将 user_id 注入到 request_context，供工具函数获取
    if ctx:
        ctx.user_id = user_id
    else:
        ctx = new_context(method="agent_run")
        ctx.user_id = user_id
    request_context.set(ctx)

    # 每轮开头清空"本轮已读 skill"集合（ContextVar 并发隔离）：避免上一轮读过
    # 的技能在下一轮被误判为"已读"而拿不到正文。
    reset_read_skills()
    # 单轮预算（H-01）：每轮一份，含墙钟 / 工具次数 / 同签名重复
    budget = run_budget.start_run()
    agent = build_agent(ctx)
    # Freeze the version used by this turn, including in the SSE worker.
    ctx.extra["turn_fps"] = safe_fingerprints(budget.variant)

    # 对话上下文隔离：优先用调用方给的 thread_id（run_agent HTTP 入口传的是
    # 会话 id），缺省才退回 user_id。
    # 2026-10-04 修正：原先硬编码 `thread_id=user_id`，**完全忽略 ctx.run_id**，
    # 导致 HTTP 层算出的 thread_id 形同虚设（同一用户不同会话会并成一条）。
    thread_id = (getattr(ctx, "run_id", None) or user_id).strip()
    # recursion_limit：LangGraph 数的是**图超步**，一次模型调用与一次工具执行各算一步。
    # 2026-12-02 对照业界后修：原来固定 10，而 max_model_calls=6 的循环需要
    # 2×6-1=11 步 ⇒ 预算还没触发，LangGraph 先把图掐了，六项终止全被跳过
    # （用户看到的是 agent_recursion_exhausted，不是我们设计的收尾话术）。
    # 现在按模型轮次上限推导，保证**预算先于框架兜底**生效。
    try:
        recursion_limit = int(os.getenv("AGENT_RECURSION_LIMIT", ""))
    except (TypeError, ValueError):
        recursion_limit = 0
    if recursion_limit <= 0:
        try:
            _model_cap = int(os.getenv("AGENT_MAX_MODEL_CALLS", "6"))
        except (TypeError, ValueError):
            _model_cap = 6
        recursion_limit = max(8, 2 * _model_cap + 1)
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": recursion_limit,
        "metadata": {"variant": budget.variant, "reply_format": reply_format(), **ctx.extra["turn_fps"]},
    }
    heal_dangling_tool_calls(agent, config)
    return agent, config


def run_agent(query: str, user_id: str = "", ctx=None, max_rounds: int | None = None):
    """
    带输出校验的 Agent 调用入口

    :param query: 用户输入
    :param user_id: 用户标识（用于数据隔离和对话隔离）
    :param ctx: 请求上下文
    :param max_rounds: 最大校验重试轮数；None = 用 `AGENT_MAX_ROUNDS`（默认 2）
    :return: Agent 执行结果（含 `_diag` 诊断字段）
    """
    agent, config = _prepare_run(user_id, ctx)
    return run_agent_with_validation(agent, query, config, max_rounds)


def run_agent_stream(query: str, user_id: str = "", ctx=None, max_rounds: int | None = None):
    """**流式版** `run_agent`（生成器）：逐条产出 `(kind, payload)` 事件。

    事件语义见 `utils.output_validator.stream_agent_with_validation` 的 docstring
    （delta / tool / replace / final）；这里只做「与同步版共用同一份前置」的委派。

    为什么要独立入口而不是给 `run_agent` 加参数：同步调用方（校验重试轮、测试、
    脚本）依赖 `run_agent` **返回 dict** 的契约；把它改成生成器会静默破坏所有调用点。
    """
    from utils.output_validator import stream_agent_with_validation

    agent, config = _prepare_run(user_id, ctx)
    yield from stream_agent_with_validation(agent, query, config, max_rounds)


def heal_dangling_tool_calls(agent, config) -> int:
    """补齐 checkpoint 里「有 tool_calls 却没有对应 ToolMessage」的消息，返回补了几条。

    ## 为什么必须有这一步（2026-10-05，实测）

    LangGraph 的 checkpointer 按 `thread_id` **持久化**每轮消息。上一次运行若在
    工具执行途中异常结束（递归上限 / LLM 超时 / 进程被杀 / 断网），checkpoint 里
    会残留：

        AIMessage(tool_calls=[{id: "call_1", name: "save_memory", ...}])   ← 有发起
        （没有对应的 ToolMessage）                                        ← 无结果

    这些 tool_calls **从未拿到结果**。下一次同 `thread_id` 的请求恢复历史后，
    LangGraph 会**重放**它们，于是每轮都在白跑工具、还没等模型反应就撞
    `recursion_limit`。用户侧表现是**该会话从此每次都失败**——同一句话重发多次
    都是同一个错，而且看起来"像模型问题"，极难定位。

    实测：同一 `user_A` 会话在修掉工具层判重后仍稳定 `GraphRecursionError`，
    原因就是早先失败运行留下的悬空 tool_calls 被反复重放。

    处置：给每个悬空 `tool_call_id` 补一条说明性的 ToolMessage（保留痕迹比删除
    历史更安全，删除要动 checkpoint 的 next 指针，风险更高）。

    2026-11-25：`LingquChatModel` 产生的 id 形如 `call_<uuid4hex>` 且每次调用
    唯一。此处按 **id 字符串精确相等** 与 ToolMessage.tool_call_id 配对，不依赖
    旧 `call_1` 序号或任何命名前缀，因此新旧 id 都能补齐；无工具重试 agent 与
    主 agent 共用同一 `build_model()` 出口，id 规则一致。
    """
    try:
        state = agent.get_state(config)
    except Exception as exc:  # noqa: BLE001 —— 拿不到状态不该阻断正常请求
        from yishu.observability import log_event

        log_event(
            "checkpoint_read_failed",
            level=logging.WARNING,
            exc_type=type(exc).__name__,
        )
        return 0

    messages = list((state.values or {}).get("messages") or [])
    if not messages:
        return 0

    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage) and m.tool_call_id}
    patch: list[ToolMessage] = []
    for msg in messages:
        if not isinstance(msg, AIMessage) or not msg.tool_calls:
            continue
        for tc in msg.tool_calls:
            call_id = tc.get("id")
            if call_id and call_id not in answered:
                patch.append(
                    ToolMessage(
                        content="（上一轮该工具调用未完成，结果不可用；如仍需该操作请重新发起）",
                        tool_call_id=call_id,
                        name=tc.get("name", ""),
                    )
                )
                answered.add(call_id)
    if not patch:
        return 0

    from yishu.observability import log_event

    try:
        agent.update_state(config, {"messages": patch})
    except Exception as exc:  # noqa: BLE001 —— 补不上就靠 invoke 兜底
        log_event(
            "checkpoint_heal_failed",
            level=logging.WARNING,
            exc_type=type(exc).__name__,
            dangling=len(patch),
        )
        return 0
    log_event(
        "checkpoint_healed",
        dangling=len(patch),
        thread_id=str(config.get("configurable", {}).get("thread_id", ""))[:40],
    )
    return len(patch)
