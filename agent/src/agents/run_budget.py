"""单轮运行预算与终止条件（任务书 03 · H-01）+ 工具失败分类（H-07）。

为什么要有这个模块
------------------
现在只有 `AGENT_RECURSION_LIMIT=10`。它只能防"无限循环"，防不了三件事：
  ① 跑了 9 步、什么都没干成、还烧了 3 万 token；
  ② 同一个工具同样的参数反复试；
  ③ 用户等了 40 秒，最后收到一个报错。

所以这里把"终止条件"从一根绳变成六项，并且在**工具执行之前**判断——
等花完了再停，等于把半句话留给用户。

六项里砍掉了"费用预算"（单轮成本以分为单位，是 coding agent 的指标），
换成"单轮最长 60 秒"，那是用户真正能感知的那一项。

状态放在 ContextVar 里：一个请求一份预算，并发请求互不影响。
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field

# ── 默认值：全部来自实测，不是拍的 ────────────────────────────────
# 依据（2026-12-01，20 轮真实入口 e2e，scripts/e2e/run_15_turns.py）：
#   每轮工具调用：均值 1.65，p50=2，**p95=3，max=3**
#   单轮耗时：均值 5.9s，p50=4.4s，**p95=13.8s，max=14.5s**
#   同一工具单轮最大：**2 次**（search_knowledge_collections / list_recent_events）
# 取"观测上限 × 4"作为默认——这是**启发式余量**，不是业界口径（业界是按 SLO
# 或压测反推）。它的作用只有一个：比观测到的正常值高一个量级，不误杀正常长任务。
# 上线前应按真实流量分布复核，别把这些数字当"标准值"。
DEFAULT_DEADLINE_S = 60.0        # ≈ 观测 max 14.5s × 4
DEFAULT_MAX_TOOL_CALLS = 12      # = 观测 p95 3 × 4
DEFAULT_MAX_REPEAT = 2           # 策略值：允许一次失败重试，第 3 次同样的调用没有意义
#: 单轮 **生成 token** 上限（不是输入 token）。实测 20 轮：输出 max 769 → ×4 ≈ 3000。
#:
#: 为什么不用输入 token 做上限：我们是"一个用户一段会话永不新开"，上下文随使用
#: 增长（实测同一会话末尾单轮输入已到 81,620），拿它设固定上限会在长会话里误杀。
#: 输入侧由上下文管理负责（C-04），这里管的是**这一轮生成/循环失控**。
#: 输入 token 仍然逐轮记进指标（H-09），只是不当闸门。
DEFAULT_MAX_TOKENS = 3000
#: 单轮**模型调用次数**上限。这是业界"max turns"的等价物：LangGraph 的
#: recursion_limit 数的是图节点步数（一次模型调用 + 一次工具执行各算一步），
#: 与用户感知的"轮"不是一回事。
#: 实测（2026-12-02，20 轮真实入口）：model_calls 均值 2.65、最大 4
#: ⇒ 取 6 = 观测 max + 2 次收尾余量。上线后按真实分布复核。
DEFAULT_MAX_MODEL_CALLS = 6
#: 单轮花费上限（美元）。默认 0 = 不设：token 上限已是成本上限的代理；
#: 美元阈值要跟着模型价目表走，没有价目来源就不拍数字。成本照常计入指标。
DEFAULT_MAX_COST_USD = 0.0

# 失败四类（H-07）：参数可纠正 / 瞬时重试 / 权限拒绝 / 需人工
FAIL_ARG = "arg"
FAIL_TRANSIENT = "transient"
FAIL_PERMISSION = "permission"
FAIL_UNKNOWN = "unknown"
#: 第五类（2026-12-02 对照业界补的）：永久错误——不存在 / 状态冲突。
#: 原来 404 落进 unknown，提示"别反复试"却没告诉模型"这东西根本不存在"，
#: 模型容易换个工具绕，或者对用户说"服务不可用"。
FAIL_NOT_FOUND = "not_found"


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


@dataclass
class RunBudget:
    started: float = field(default_factory=time.monotonic)
    deadline_s: float = DEFAULT_DEADLINE_S
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS
    max_repeat: int = DEFAULT_MAX_REPEAT
    #: H-02：给"收尾"预留的额度比例（时间与调用次数共用）。0.2 = 最后 20% 只收尾不再开新事。
    #: 收尾预留：12 次额度里留 2.4 次（≥2 次，够"再取一次数 + 落一句回复"）
    reserve_ratio: float = 0.2
    #: H-10 灰度：False = 只观测不拦截（shadow），用于小流量试行新规则
    enforce: bool = True
    #: 同一个工具在本轮最多调几次（换参数硬找也算循环）
    max_per_tool: int = 6          # = 观测同工具 max 2 × 3
    #: 破坏性工具单轮上限（删除/导出这类有后果的，业界共识是单独限死）
    max_destructive: int = 3
    #: 结果哈希 → 出现次数。换参数却拿到同样结果 = 近似循环
    result_hashes: dict[str, int] = field(default_factory=dict)
    #: 生成 token 上限（累计 output）。0 = 不设。**执行前**判，挡"下一次工具调用"。
    max_tokens: int = DEFAULT_MAX_TOKENS
    #: 模型调用次数上限（0 = 不设）。在**每次模型调用前**判，命中即进入收尾轮
    max_model_calls: int = DEFAULT_MAX_MODEL_CALLS
    model_calls: int = 0
    #: 已经进入"只说话、不许再调工具"的收尾轮（由 wrap_model_call 中间件置位）
    wrapup: bool = False
    #: 软拦截记录（只挡某个签名/某个工具，不影响本轮继续用别的工具）
    soft_stops: list[str] = field(default_factory=list)
    #: 单轮花费上限（美元）。0 = 不设。0 也可能因为网关没回成本而"看起来没花钱"。
    max_cost_usd: float = DEFAULT_MAX_COST_USD
    #: 本轮累计用量（模型每回一次就累加一次；工具循环里一轮可能有多次模型调用）
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_total: int = 0
    cost_usd: float = 0.0
    #: 网关是否回过成本。False 时 cost_usd 的 0 不能当"免费"解读。
    cost_known: bool = False
    #: 被判定"别再重复"的具体签名。**只拦这一个**，不连坐其它工具
    blocked_signature: str = ""
    #: 最近 N 个调用签名（窗口计数）。只看"连续"抓不到 A→B→A 振荡
    recent_signatures: deque[str] = field(default_factory=lambda: deque(maxlen=8))
    #: 结果重复到该停的工具：**只拦这个工具**，不算硬停（别把别的工具一起锁死）
    blocked_tools: set[str] = field(default_factory=set)
    tool_calls: int = 0
    repeat_streak: int = 0
    last_signature: str = ""
    stop_reason: str = ""
    tool_dist: dict[str, int] = field(default_factory=dict)
    failures: dict[str, int] = field(default_factory=dict)
    variant: str = "B"
    #: 并行工具调用会同时改计数（LangGraph 可能批量执行），必须加锁
    _lock: object = field(default_factory=threading.Lock, repr=False, compare=False)

    # ── 判定 ──────────────────────────────────────────────────
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def remaining_s(self) -> float:
        """距离墙钟上限还剩多少秒（可能为负）。"""
        return self.deadline_s - self.elapsed()

    def check(self, tool: str, args: object) -> str:
        """执行**之前**调用。返回非空字符串 = 不要执行，直接把这句话回给模型。"""
        # 注意：这里也必须看 enforce。第一版漏了——影子模式第 4 次调用
        # 会被这个守卫拦住，等于"只观测"名不副实（已被测试抓出）。
        if self.stop_reason and self.enforce:
            return self.stop_reason
        if tool in self.blocked_tools:
            return (
                f"{tool} 刚才换参数拿到的结果一样，再调也是这个。"
                f"用已有结果回答，或者告诉他没找到。"
            )
        if self.elapsed() > self.deadline_s:
            self.stop_reason = (
                f"这一轮已经超过 {int(self.deadline_s)} 秒了。别再调工具，"
                f"用已有信息把话说完；没做完就直说没做完。"
            )
            if self.enforce:      # 影子模式不拦（否则 A 组连长任务都跑不完）
                return self.stop_reason
        # H-02：预留额度 —— 进入收尾区后不再开新动作，保证"能把话说完整"
        if self.reserve_ratio > 0:
            if self.elapsed() > self.deadline_s * (1 - self.reserve_ratio):
                self.stop_reason = (
                    "时间过去大半了。别开新的事，先把已经查到的说清楚；"
                    "没做完就说没做完。"
                )
                if self.enforce:
                    return self.stop_reason
            if self.tool_calls >= max(1, int(self.max_tool_calls * (1 - self.reserve_ratio))):
                self.stop_reason = (
                    f"工具已经调了 {self.tool_calls} 次，到收尾的时候了。"
                    f"用已有信息回答；不够就告诉他这次只做到哪一步。"
                )
                if self.enforce:
                    return self.stop_reason
        # 成本 / token：业界四类上限里的第四类（轮次/次数/墙钟/成本）。
        # 只在**模型已经回来、下一次工具调用之前**判——token 是模型消费的，
        # 调工具前这一刻是唯一能"停得住"的时点。
        if self.max_tokens > 0 and self.tokens_out >= self.max_tokens:
            self.stop_reason = (
                f"这一轮已经生成了 {self.tokens_out} token（上限 {self.max_tokens}）。"
                f"别再调工具，用已有信息把话说完。"
            )
            if self.enforce:
                return self.stop_reason
        if self.max_cost_usd > 0 and self.cost_usd >= self.max_cost_usd:
            self.stop_reason = (
                f"这一轮的花费已经到上限（${self.cost_usd:.4f}）。"
                f"别再调工具，用已有信息把话说完。"
            )
            if self.enforce:
                return self.stop_reason
        if tool in self.DESTRUCTIVE and self.tool_dist.get(tool, 0) >= self.max_destructive:
            self.stop_reason = (
                f"{tool} 这类有后果的操作一轮最多 {self.max_destructive} 次，已经用完了。"
                f"先把结果告诉他。"
            )
            if self.enforce:
                return self.stop_reason
        if self.tool_dist.get(tool, 0) >= self.max_per_tool:
            self.stop_reason = (
                f"{tool} 这一轮已经调了 {self.tool_dist.get(tool, 0)} 次。"
                f"换个做法，或者用已有信息回答；不够就说这次只做到哪一步。"
            )
            if self.enforce:
                return self.stop_reason
        if self.tool_calls >= self.max_tool_calls:
            self.stop_reason = (
                f"这一轮工具已经调了 {self.tool_calls} 次。别再调，"
                f"用已有信息回答；不够就告诉他这次只做到哪一步。"
            )
            if self.enforce:
                return self.stop_reason

        sig = signature(tool, args)
        if sig and sig == self.blocked_signature:
            # 只挡这一个签名：用户可能还要用别的工具（比如先把结果存下来）
            return (
                f"这个调用（{tool}）刚才已经重复过，结果不会变。"
                f"换别的做法，或者用别的工具；都没有就把现在的结果告诉他。"
            )
        with self._lock:                       # type: ignore[attr-defined]
            self.last_signature = sig
            self.recent_signatures.append(sig)
            # 窗口计数：A→B→A 也计入同一个签名（只看连续会被交替调用绕过，
            # 这是业界 loop detection 与 OpenHands stuck detector 的共同口径）
            streak = sum(1 for item in self.recent_signatures if item == sig)
            self.repeat_streak = streak
        if streak > self.max_repeat:
            # 不设全局 stop_reason：那会把**其它工具**一起锁死（审计 B1 场景 1）。
            # 只记这个签名，下一次同签名调用被挡；别的工具照常可用。
            if self.enforce:
                # 软拦截：只挡这个签名，**不设 stop_reason**。
                # 设了它，check() 顶部守卫会把所有工具一起锁死（审计 P0-3 的残留）：
                # 用户可能还需要把已有结果存下来，或换个工具查别的字段。
                self.blocked_signature = sig
                return (
                    f"你已经用同样的参数调过 {tool} {self.max_repeat} 次了，结果不会变。"
                    f"换别的做法，或者用别的工具；都不行就把现在的结果告诉他。"
                )
            self.soft_stops.append(f"同签名重复（影子）：{tool}")
            return ""

        # 放行：先占名额再返回（并行调用才不会一起冲过上限）
        self._reserve(tool)
        return ""

    #: 有后果的工具：单独限次（业界：发邮件/下单/删文件 每次任务 ≤3）
    #: `export` 是**读类**（只生成一份导出文件、可重复），不能和删除/写入混在一起：
    #: 它既在 READ_TOOLS 里可自动重试，又在这里被限次，两边口径互相打脸（调研发现）。
    DESTRUCTIVE = ("delete_memory", "delete_knowledge_collection", "save_memory",
                   "save_knowledge_collection", "record_person")

    def record_result(self, tool: str, text: str) -> str:
        """执行之后记结果指纹；返回非空 = 结果重复到该停了（近似循环）。"""
        import hashlib

        h = hashlib.sha1(f"{tool}|{text[:500]}".encode("utf-8", "ignore")).hexdigest()[:12]
        with self._lock:  # type: ignore[attr-defined]
            self.result_hashes[h] = self.result_hashes.get(h, 0) + 1
            n = self.result_hashes[h]
        if n >= 3:
            if not self.enforce:
                self.soft_stops.append(f"结果重复（影子）：{tool}")
                return ""
            # 软拦截：只封这个工具，不设 stop_reason（否则别的工具被连坐）
            self.blocked_tools.add(tool)
            return (
                f"{tool} 换了参数但拿到的结果一样（已经 {n} 次），再调也是这个。"
                f"用已有结果回答，或者告诉他没找到。"
            )
        return ""

    def _reserve(self, tool: str) -> None:
        """放行时立刻占掉一个名额（在锁内）。

        为什么不在 record 里计数：并行工具调用会同时通过 check，
        之后再各自 record —— 上限 2 的情况下实测能放行 6 个（审计 P2-8）。
        预占之后，"通过"与"计数"是同一个原子动作。
        """
        with self._lock:                       # type: ignore[attr-defined]
            self.tool_calls += 1
            # 每个工具的分布也必须**预占**：只在 record 里加，并行时
            # 6 个同工具调用会同时通过 max_per_tool 检查（审计 P2-8 的同类问题）。
            self.tool_dist[tool] = self.tool_dist.get(tool, 0) + 1

    def record(self, tool: str) -> None:
        """执行之后调用：分布已在 check 预占，这里保留为兼容入口（不再计数）。"""
        return None

    def note_model_call(self) -> bool:
        """每次**模型调用前**记一次；返回 True = 这一轮该收尾了（不许再调工具）。

        为什么把"轮次"放在模型调用而不是工具调用：用户感知的一"轮"是模型说了几次话，
        不是工具跑了几次。LangGraph 的 recursion_limit 数的是图节点步数（模型一步、
        工具一步），两者对不上——业界（OpenAI Agents SDK 的 max_turns）也是按模型轮次。
        """
        with self._lock:                       # type: ignore[attr-defined]
            self.model_calls += 1
            n = self.model_calls
        # 墙钟在这一层也要判：原来只在工具执行前判，模型连续两次慢调用就绕过去了
        if not self.stop_reason and self.elapsed() > self.deadline_s:
            self.stop_reason = (
                f"这一轮已经超过 {int(self.deadline_s)} 秒了。别再调工具，"
                f"用已有信息把话说完；没做完就直说没做完。"
            )
        if self.max_model_calls > 0 and n >= self.max_model_calls and not self.stop_reason:
            self.stop_reason = (
                f"这一轮模型已经调了 {n} 次，到收尾的时候了。"
                f"别再调工具，用已有信息把话说完。"
            )
        return bool(self.stop_reason)

    def record_failure(self, kind: str) -> None:
        with self._lock:                       # type: ignore[attr-defined]
            self.failures[kind] = self.failures.get(kind, 0) + 1

    def record_usage(
        self,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        cost_usd: float | None = None,
    ) -> None:
        """累加一次模型调用（或一次改写调用）的用量。

        `cost_usd=None` 表示"这一次没拿到成本"——不把它当 0 累加，
        否则有成本的调用会被无成本的调用稀释（0 是未知，不是免费）。
        """
        with self._lock:                       # type: ignore[attr-defined]
            self.tokens_in += max(int(prompt_tokens or 0), 0)
            self.tokens_out += max(int(completion_tokens or 0), 0)
            self.tokens_total += max(int(total_tokens or 0), 0)
            if cost_usd is not None:
                self.cost_usd += max(float(cost_usd), 0.0)
                self.cost_known = True

    def summary(self) -> dict:
        return {
            "variant": self.variant,
            "enforce": self.enforce,
            "tool_calls": self.tool_calls,
            "elapsed_ms": int(self.elapsed() * 1000),
            "repeat_streak": self.repeat_streak,
            # token / 成本：H-01 的第四类上限 + H-09 的成本指标共用这一份数
            "model_calls": self.model_calls,
            "wrapup": self.wrapup,
            "soft_stops": list(self.soft_stops),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "tokens_total": self.tokens_total,
            "cost_usd": round(self.cost_usd, 6),
            "cost_known": self.cost_known,
            # 影子模式下 stop_reason 也会被记（用于对比），所以必须区分
            # "真的拦了" 与 "本该拦但只记录"（审计 P2-8）
            "stopped": self.stop_reason[:60] if self.enforce else "",
            "would_stop": self.stop_reason[:60] if not self.enforce else "",
            "tool_dist": dict(self.tool_dist),
            "failures": dict(self.failures),
        }


def signature(tool: str, args: object) -> str:
    """同名同参的指纹。只取摘要，不落参数值（隐私纪律同 observability）。"""
    raw = f"{tool}|{args!r}"
    return f"{tool}:{hashlib.sha1(raw.encode('utf-8', 'ignore')).hexdigest()[:12]}"


# ── 存放位置：挂在请求上下文上，而不是单独的 ContextVar ──────────────
# 2026-12-01 实测踩过的坑：一开始用独立 ContextVar 存预算，结果
# `budget.tool_calls=2` 而实际调了 4 次——LangGraph 把节点丢进线程池，
# ContextVar 被**复制**到子线程，子线程里的 `record()` 改的是副本，
# 回不到主线程。改成"对象挂在 request_context.extra 上"：ContextVar 复制的是
# **引用**，改对象字段处处可见。
import threading

_LOCAL = threading.local()


def _fallback() -> RunBudget:
    """无请求上下文时（测试/脚本）的兜底。按线程隔离，避免并发共享计数。"""
    b = getattr(_LOCAL, "budget", None)
    if not isinstance(b, RunBudget):
        b = RunBudget()
        _LOCAL.budget = b
    return b


def _current_user() -> str:
    try:
        from yishu.context import request_context

        ctx = request_context.get()
        return str(getattr(ctx, "user_id", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def start_run() -> RunBudget:
    """每轮开头重置。参数从环境变量读，便于按环境调。"""
    global _FALLBACK
    from agents.rollout import variant_for

    v = variant_for(_current_user())
    b = RunBudget(
        deadline_s=_env_float("AGENT_RUN_DEADLINE_S", DEFAULT_DEADLINE_S),
        max_tool_calls=_env_int("AGENT_MAX_TOOL_CALLS", DEFAULT_MAX_TOOL_CALLS),
        max_repeat=_env_int("AGENT_MAX_REPEAT_CALL", DEFAULT_MAX_REPEAT),
        max_per_tool=_env_int("AGENT_MAX_PER_TOOL", 6),
        max_tokens=_env_int("AGENT_MAX_TOKENS", DEFAULT_MAX_TOKENS),
        max_model_calls=_env_int("AGENT_MAX_MODEL_CALLS", DEFAULT_MAX_MODEL_CALLS),
        max_cost_usd=_env_float("AGENT_MAX_COST_USD", DEFAULT_MAX_COST_USD),
        reserve_ratio=_env_float("AGENT_RESERVE_RATIO", 0.2),
        # 灰度：B 组才真正拦截，A 组只记录（shadow）——用来验证规则准不准
        enforce=(v == "B"),
        variant=v,
    )
    try:
        from yishu.context import request_context

        ctx = request_context.get()
        if ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
            ctx.extra["run_budget"] = b
            return b
    except Exception:  # noqa: BLE001 —— 没有上下文时退回模块级实例（测试/脚本）
        pass
    _LOCAL.budget = b
    return b


def current() -> RunBudget | None:
    try:
        from yishu.context import request_context

        ctx = request_context.get()
        b = (getattr(ctx, "extra", None) or {}).get("run_budget") if ctx else None
        if isinstance(b, RunBudget):
            return b
    except Exception:  # noqa: BLE001
        pass
    return _fallback()


def reset() -> None:
    """清空（测试用）。"""
    _LOCAL.budget = RunBudget()
    try:
        from yishu.context import request_context

        ctx = request_context.get()
        if ctx is not None and isinstance(getattr(ctx, "extra", None), dict):
            ctx.extra.pop("run_budget", None)
    except Exception:  # noqa: BLE001
        pass


# ── H-07：失败分四类 ──────────────────────────────────────────────
#: 判定顺序有意义：先看权限（最确定），再看参数（可纠正），再看瞬时。
_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (FAIL_PERMISSION, ("401", "403", "权限", "未授权", "forbidden", "consent_required", "不属于当前用户")),
    (FAIL_NOT_FOUND, ("404", "409", "not found", "不存在", "未找到", "冲突", "已存在", "已被删除")),
    (FAIL_ARG, ("400", "422", "参数", "invalid", "missing", "required", "schema", "类型", "枚举")),
    (FAIL_TRANSIENT, ("408", "429", "500", "502", "503", "504", "timeout", "timed out",
                      "unavailable", "connection", "transient")),
)

#: HTTP 状态码优先于文本关键字：状态码是协议层事实，文本是我们自己写的。
_STATUS_KIND = {
    400: FAIL_ARG, 401: FAIL_PERMISSION, 403: FAIL_PERMISSION, 404: FAIL_NOT_FOUND,
    408: FAIL_TRANSIENT, 409: FAIL_NOT_FOUND, 422: FAIL_ARG, 429: FAIL_TRANSIENT,
    500: FAIL_TRANSIENT, 502: FAIL_TRANSIENT, 503: FAIL_TRANSIENT, 504: FAIL_TRANSIENT,
}


def classify_failure(text: str, exc_type: str = "", status_code: int | None = None) -> str:
    """把工具失败归到五类之一。状态码优先，其次文本与异常类型；**不读隐私内容**。"""
    if status_code in _STATUS_KIND:
        return _STATUS_KIND[status_code]
    blob = f"{text} {exc_type}".lower()
    for kind, needles in _HINTS:
        if any(n.lower() in blob for n in needles):
            return kind
    return FAIL_UNKNOWN


#: 四类各自的**下一步**：告诉模型"接下来怎么做"，不是只说"失败了"。
#: 注意：这只是 hint。真正的错误诊断（哪个参数错、HTTP 几）必须一起回给模型——
#: Anthropic 官方工具文档明确要求"写有指导性的错误消息，不要只给 failed"，
#: 并把 is_error=true 作为结构化信号；LangChain/LangGraph 的等价物是
#: ToolMessage.status="error"。只回一句通用话术会让模型只能瞎猜（旧实现的问题）。
REPLY = {
    FAIL_ARG: "参数不对。看一下必填项和类型，改对再试一次；同一组参数别无改动硬重试。",
    FAIL_TRANSIENT: "这次没连上。可以再试一次；还不行就跟他说稍后再试。",
    FAIL_PERMISSION: "没权限。别换别的工具绕，直接告诉他去设置里开一下。",
    FAIL_NOT_FOUND: "这东西不存在，或者状态已经变了。别再换个工具绕，如实告诉他没找到。",
    FAIL_UNKNOWN: "这个错处理不了。先告诉他这次没成，别反复试。",
}

_RETRYABLE = {FAIL_TRANSIENT}


def error_detail(kind: str, raw: str, exc_type: str = "") -> str:
    """从错误原文里抽"可指导纠错的结构化事实"，其余一律丢弃。"""
    import re as _re

    blob = str(raw or "")
    facts: list[str] = []
    if not exc_type:
        # LangChain 把工具异常格式化成 "Error invoking tool ... RuntimeError: ..."，
        # 这里只抽**类名**（白名单式，不带任何原文）。
        found = _re.search(r"\b([A-Z][A-Za-z0-9_]*(?:Error|Exception))\b", blob)
        exc_type = found.group(1) if found else ""
    if exc_type:
        facts.append(str(exc_type)[:40])
    status = _re.search(r"\b(4\d{2}|5\d{2})\b", blob)
    if status:
        facts.append(f"HTTP {status.group(1)}")
    fields = _re.findall(
        r"(?:field|param(?:eter)?|参数|必填项)['\"：:\s]*([A-Za-z_][\w.]{0,30})",
        blob,
        _re.IGNORECASE,
    )
    if fields:
        facts.append("字段 " + ", ".join(dict.fromkeys(fields[:3])))
    return "；".join(facts)


def failure_reply(kind: str, tool: str, exc_type: str = "", raw: str = "") -> str:
    """失败回灌正文：**结构化信号 + 诊断 + 下一步**，而不是一句通用话术。"""
    detail = error_detail(kind, raw, exc_type)
    head = f"[工具失败] {tool} kind={kind} retryable={'yes' if kind in _RETRYABLE else 'no'}"
    lines = [head]
    if detail:
        lines.append(f"诊断：{detail}")
    lines.append(f"下一步：{REPLY.get(kind, REPLY[FAIL_UNKNOWN])}")
    return "\n".join(lines)

