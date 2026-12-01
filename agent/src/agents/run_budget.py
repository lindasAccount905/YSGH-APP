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
from dataclasses import dataclass, field

# ── 默认值：全部来自实测，不是拍的 ────────────────────────────────
# 依据（2026-12-01，20 轮真实入口 e2e，scripts/e2e/run_15_turns.py）：
#   每轮工具调用：均值 1.65，p50=2，**p95=3，max=3**
#   单轮耗时：均值 5.9s，p50=4.4s，**p95=13.8s，max=14.5s**
#   同一工具单轮最大：**2 次**（search_knowledge_collections / list_recent_events）
# 取"观测上限 × 4"作为默认，留出复杂任务的余量，同时不把长任务误杀。
DEFAULT_DEADLINE_S = 60.0        # ≈ 观测 max 14.5s × 4
DEFAULT_MAX_TOOL_CALLS = 12      # = 观测 p95 3 × 4
DEFAULT_MAX_REPEAT = 2           # 策略值：允许一次失败重试，第 3 次同样的调用没有意义

# 失败四类（H-07）：参数可纠正 / 瞬时重试 / 权限拒绝 / 需人工
FAIL_ARG = "arg"
FAIL_TRANSIENT = "transient"
FAIL_PERMISSION = "permission"
FAIL_UNKNOWN = "unknown"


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
    #: 被判定"别再重复"的具体签名。**只拦这一个**，不连坐其它工具
    blocked_signature: str = ""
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

    def check(self, tool: str, args: object) -> str:
        """执行**之前**调用。返回非空字符串 = 不要执行，直接把这句话回给模型。"""
        # 注意：这里也必须看 enforce。第一版漏了——影子模式第 4 次调用
        # 会被这个守卫拦住，等于"只观测"名不副实（已被测试抓出）。
        if self.stop_reason and self.enforce:
            return self.stop_reason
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
            if sig == self.last_signature:
                self.repeat_streak += 1
            else:
                self.last_signature = sig
                self.repeat_streak = 1
            streak = self.repeat_streak
        if streak > self.max_repeat:
            # 不设全局 stop_reason：那会把**其它工具**一起锁死（审计 B1 场景 1）。
            # 只记这个签名，下一次同签名调用被挡；别的工具照常可用。
            if self.enforce:
                self.blocked_signature = sig
                self.stop_reason = f"同签名重复：{tool}"
                return (
                    f"你已经用同样的参数调过 {tool} {self.max_repeat} 次了，结果不会变。"
                    f"换别的做法，或者用别的工具；都不行就把现在的结果告诉他。"
                )
            self.stop_reason = f"同签名重复（影子）：{tool}"
            return ""

        # 放行：先占名额再返回（并行调用才不会一起冲过上限）
        self._reserve()
        return ""

    #: 有后果的工具：单独限次（业界：发邮件/下单/删文件 每次任务 ≤3）
    DESTRUCTIVE = ("delete_memory", "delete_knowledge_collection",
                   "export_knowledge_collections", "save_memory",
                   "save_knowledge_collection", "record_person")

    def record_result(self, tool: str, text: str) -> str:
        """执行之后记结果指纹；返回非空 = 结果重复到该停了（近似循环）。"""
        import hashlib

        h = hashlib.sha1(f"{tool}|{text[:500]}".encode("utf-8", "ignore")).hexdigest()[:12]
        with self._lock:  # type: ignore[attr-defined]
            self.result_hashes[h] = self.result_hashes.get(h, 0) + 1
            n = self.result_hashes[h]
        if n >= 3:
            # 同样不设全局 stop_reason（否则别的工具也被连坐）
            self.stop_reason = f"结果重复：{tool}"
            if not self.enforce:
                self.stop_reason = f"结果重复（影子）：{tool}"
                return ""
            return (
                f"{tool} 换了参数但拿到的结果一样（已经 {n} 次），再调也是这个。"
                f"用已有结果回答，或者告诉他没找到。"
            )
        return ""

    def _reserve(self) -> None:
        """放行时立刻占掉一个名额（在锁内）。

        为什么不在 record 里计数：并行工具调用会同时通过 check，
        之后再各自 record —— 上限 2 的情况下实测能放行 6 个（审计 P2-8）。
        预占之后，"通过"与"计数"是同一个原子动作。
        """
        with self._lock:                       # type: ignore[attr-defined]
            self.tool_calls += 1

    def record(self, tool: str) -> None:
        """执行之后调用：只记分布，不再加总数（总数已在 check 里预占）。"""
        with self._lock:                       # type: ignore[attr-defined]
            self.tool_dist[tool] = self.tool_dist.get(tool, 0) + 1

    def record_failure(self, kind: str) -> None:
        with self._lock:                       # type: ignore[attr-defined]
            self.failures[kind] = self.failures.get(kind, 0) + 1

    def summary(self) -> dict:
        return {
            "variant": self.variant,
            "enforce": self.enforce,
            "tool_calls": self.tool_calls,
            "elapsed_ms": int(self.elapsed() * 1000),
            "repeat_streak": self.repeat_streak,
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
    (FAIL_PERMISSION, ("403", "权限", "未授权", "forbidden", "consent_required", "不属于当前用户")),
    (FAIL_ARG, ("422", "参数", "invalid", "missing", "required", "schema", "类型", "枚举")),
    (FAIL_TRANSIENT, ("timeout", "timed out", "429", "503", "unavailable", "connection", "transient")),
)


def classify_failure(text: str, exc_type: str = "") -> str:
    """把工具失败归到四类之一。只看返回文本与异常类型，**不读隐私内容**。"""
    blob = f"{text} {exc_type}".lower()
    for kind, needles in _HINTS:
        if any(n.lower() in blob for n in needles):
            return kind
    return FAIL_UNKNOWN


#: 四类各自的回灌话术：告诉模型"下一步该做什么"，不是只说"失败了"。
REPLY = {
    FAIL_ARG: "参数不对（{tool}）。看一下必填项和类型，改对再试一次。",
    FAIL_TRANSIENT: "这次没连上（{tool}）。可以再试一次；还不行就跟他说稍后再试。",
    FAIL_PERMISSION: "没权限（{tool}）。别换别的工具绕，直接告诉他去设置里开一下。",
    FAIL_UNKNOWN: "这个错处理不了（{tool} / {exc}）。先告诉他这次没成，别反复试。",
}


def failure_reply(kind: str, tool: str, exc_type: str = "") -> str:
    return REPLY.get(kind, REPLY[FAIL_UNKNOWN]).format(tool=tool, exc=exc_type or "未知")
