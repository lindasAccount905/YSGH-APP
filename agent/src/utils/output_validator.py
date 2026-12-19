"""
忆光 Agent 输出质量校验器

检查 Agent 回复是否符合输出标准，不通过则反馈问题供重试。
校验项：
1. 格式合规性 - 禁展示内容形式/记忆ID
2. 分类合法性 - 在枚举范围内
3. 重复工具调用 - 同一工具不重复调用存同一条记忆
4. 能力边界 - 禁止输出代码块/SQL语句/编程内容
5. 语言限制 - 必须使用中文回复，禁止使用英文
6. 共情校验 - 有没有接住（判定在 backend，单一真源）
7. 存记完成态 - 不在话里报"存好了/记下了"
8. 删除声明对账 - 说删了就得真删；说永久就得真的不可找回（读 undoable）
9. 失败不报完成 - 工具这一轮失败，回复里不许说"存好了/改好了"
"""

import json
import logging
import os
import re
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage

from utils.reply_delivery import PREVIEW_HOLD, delivered_text, receipt

logger = logging.getLogger(__name__)

# 重试所需的最小剩余预算（秒）：低于它就不值得再跑一轮——
# 一轮最少也要几秒，用户宁可拿到不完美但及时的回复。
_MIN_RETRY_BUDGET_S = 5.0

# 不可重试的判定关键字（命中即判定为「副作用已发生，重跑无意义」）。
# 2026-10-04：原来「重复调用 save_memory」会触发**整条 agent 重跑**（含工具链、
# 写库、数十秒），而记忆**第一次就已经写进去了** —— 重试纯属浪费并放大副作用。
_TERMINAL_MARKERS = ("重复调用", "保存相同内容", "请勿重复保存")

#: 共情相关阶段**独立预算**（不占主对话预算）。
#: 形态参照 WorkBuddy 的 stage 预算：每个阶段给 `budget_ms` + `budget_chars`，
#: 超时/超长就降级，而不是把整轮对话拖死。实测一次 judge 约 1–3s、一次改写约 3–6s。
_EMPATHY_JUDGE_BUDGET_S = 2.5
_EMPATHY_REWRITE_BUDGET_S = 8.0
_EMPATHY_JUDGE_CHARS = 1200
_EMPATHY_REWRITE_CHARS = 1500

#: 共情校验的 issue 前缀（见 `OutputValidator._check_empathy`）。
_EMPATHY_MARKER = "没有接住对方说的事"

#: 报"存/记"完成态的 issue 前缀。
_CONFIRM_MARKER = "报了“存/记”的完成态"

#: 回复形态（P-05）：只拦"明显跑飞"，不替代 sp 的语气要求。
#: 800 字 / 12 句是**工程阈值**（不是论文值）；先抓长文，稳定后再收紧。
_MAX_REPLY_CHARS = 800
_MAX_REPLY_SENTENCES = 12
_SHAPE_MARKER = "回复过长"


def _classify_issues(issues: str) -> tuple[bool, str]:
    """把校验失败原因分级：可重试（纯输出形态）/ 不可重试（副作用已发生）。

    返回 `(retryable, reason)`；`reason` 为短代码，用于日志与 `_diag.status`。
    """
    text = issues or ""
    for marker in _TERMINAL_MARKERS:
        if marker in text:
            return False, "duplicate_tool_call"
    # 共情类单独归类：修法不是"整轮重跑"（会重跑工具链、又慢又可能重复写库），
    # 而是"只改写这句话"（见 `_rewrite_reply_only`）。
    if _EMPATHY_MARKER in text:
        return True, "empathy"
    if _CONFIRM_MARKER in text:
        return True, "style"
    if _SHAPE_MARKER in text:
        return True, "length"
    return True, "output_shape"


_REWRITE_SYSTEM = (
    "你在帮一个陪伴型助手改写一句话。只做改写，不要解释，不要加引号或任何前缀，不要声称已经保存/记录了对方说的话。"
)


def _record_call_usage(message: object) -> None:
    """把一次"校验侧"模型调用（改写 / judge）的用量记进本轮预算。

    这些调用同样花钱、同样吃 token；不记的话成本指标会系统性偏低。
    """
    try:
        from agents.run_budget import current
        from yishu.observability import extract_usage

        budget = current()
        if budget is None:
            return
        usage = extract_usage(message)
        meta = getattr(message, "response_metadata", None) or {}
        cost = meta.get("cost_usd") if isinstance(meta, dict) else None
        budget.record_usage(
            usage.get("tokens_in", 0),
            usage.get("tokens_out", 0),
            usage.get("tokens_total", 0),
            float(cost) if isinstance(cost, (int, float)) else None,
        )
    except Exception:  # noqa: BLE001 —— 记账失败不能影响改写
        pass


def _invoke_with_budget(messages: list, budget_s: float) -> str | None:
    """在独立预算内跑一次模型调用；超时/失败返回 None（调用方降级）。

    用线程池而不是信号：校验器跑在 uvicorn 线程里，signal 只能主线程用。
    超时后线程会继续跑完（无法强杀），但主流程不再等它——对"增强路径"可接受。
    """
    import concurrent.futures

    def call() -> str:
        from lingqu_chat_model import build_model

        out = build_model(purpose="chat").invoke(messages)
        _record_call_usage(out)
        text = getattr(out, "content", "") or ""
        if isinstance(text, list):
            text = "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in text)
        return str(text).strip()

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(call)
        try:
            return future.result(timeout=budget_s) or None
        except Exception as exc:  # noqa: BLE001 —— 增强路径失败一律降级
            logger.warning("共情阶段超时/失败（%.1fs）: %s", budget_s, str(exc)[:100])
            return None


def _rewrite_reply_only(user_text: str, reply_text: str, issue: str) -> str | None:
    """只改写回复这一句，不重跑 agent、不碰工具。

    为什么不走整轮重跑：重跑会把已执行过的工具（save_memory 等）再执行一遍，
    实测一轮 21s 起步并触发重复调用；而这里要修的只是**措辞**。
    独立预算（`_EMPATHY_REWRITE_BUDGET_S`），失败返回 None 由调用方退回原回复。
    """
    from langchain_core.messages import HumanMessage, SystemMessage

    prompt = (
        f"对方刚才说的是：{user_text[:600]}\n\n"
        f"你原本的回复：{reply_text[:600]}\n\n"
        f"这句话的问题：{issue[:200]}\n\n"
        "请改写这句话：先点到他说的具体内容（人/事/原话），接住他的感受；"
        '不要给建议清单，不要评判，不要说"记好了/已保存"。只输出改写后的正文。'
    )
    text = _invoke_with_budget(
        [SystemMessage(content=_REWRITE_SYSTEM), HumanMessage(content=prompt)],
        _EMPATHY_REWRITE_BUDGET_S,
    )
    return text[:_EMPATHY_REWRITE_CHARS] if text else None


#: 短回复阈值：超过这个长度，通常已经带了内容，不再触发改写（宁漏不错杀）。
_EMPATHY_SHORT_REPLY_CHARS = 30

#: 判定"有没有提到对方说的东西"时排除的高频字（与 backend 守卫同一口径）。
_STOP_CHARS = frozenset(
    "的了在是我你他她它这那有就都也很还吗呢吧啊么和与跟把被给对从到说个不没要会能可先再才又今昨明早晚点分秒周年月日"
)


def _content_chars(text: str) -> set[str]:
    """取一段话里的实义汉字（去高频虚字与时间字）。"""
    return {c for c in re.findall(r"[\u4e00-\u9fff]", text or "") if c not in _STOP_CHARS}


#: judge 用**独立角色与 prompt**（不是 actor 的 prompt）。
#: 业界结论：同一个模型既当 actor 又当 judge 会出现确认偏误与模式坍缩，
#: 所以这里把角色定成"严格的读者"，只回答一个二值问题。
_JUDGE_SYSTEM = (
    "你是一个严格的读者。只判断一件事：这句回复有没有真的接住对方说的话。\n"
    "算接住：提到了他说的具体内容（人、事、原话），或承认了这件事对他的分量。\n"
    "不算接住：只有礼貌收尾（'早点休息'）、给建议清单、转移话题、"
    "复述自己的操作（'记好了/已保存'）、空泛安慰（'没事的'）。\n"
    '只输出 JSON，不要别的：{"caught": true 或 false, "reason": "不超过20字"}'
)


def _judge_empathy(user_text: str, reply_text: str) -> tuple[bool, str] | None:
    """语义复核：规则粗筛命中后，由 judge 判断"到底接没接住"。

    返回 `(caught, reason)`；judge 不可用/超时/解析失败返回 None（调用方 fail-open）。
    为什么必须有这一层：`name/acknowledge` 是语义判断，用字符重合去做必然误判
    （实测把「妈住院了——…」判成没点名）。规则只该做粗筛。
    """
    import json as _json

    from langchain_core.messages import HumanMessage, SystemMessage

    prompt = f"对方：{user_text[:600]}\n回复：{reply_text[:600]}"
    text = _invoke_with_budget(
        [SystemMessage(content=_JUDGE_SYSTEM), HumanMessage(content=prompt)],
        _EMPATHY_JUDGE_BUDGET_S,
    )
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        data = _json.loads(match.group(0))
    except ValueError:
        return None
    caught = data.get("caught")
    if not isinstance(caught, bool):
        return None
    return caught, str(data.get("reason") or "")[:40]


# 禁展示字段正则模式（情绪和主题现在允许展示，仅禁止内容形式和ID）
FORBIDDEN_PATTERNS = [
    (r"content_format|内容形式[：:]", "内容形式(content_format)"),
    (r"记忆ID[：:]|收藏ID[：:]|memory_id|collection_id", "记忆/收藏ID"),
]

# 合法分类枚举（L1-A 记忆分类 + L1-B 收藏分类）
VALID_CATEGORIES = {
    "情绪",
    "事件",
    "想法",
    "灵感",
    "人物",
    "地点",
    "待分类",
    "文章",
    "帖子",
    "观点",
    "数据",
    "图片",
    "其他",
}

# 能力边界：检测代码块和SQL语句
CODE_BLOCK_PATTERN = re.compile(r"```\s*\w*", re.IGNORECASE)
SQL_PATTERN = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|DROP\s+TABLE|ALTER\s+TABLE|CREATE\s+DATABASE)\b",
    re.IGNORECASE,
)

# 语言限制：原来的 `[a-zA-Z]{3,}` 把**任何** 3 个以上字母的片段都算英文，
# 于是 `体检报告.docx` 里的 docx、`example.com` 里的 example、人名 "DeepSeek"
# 全被判违规；而重写只能改写措辞，改不掉用户自己说的文件名 —— 实测 20 轮里
# 7 轮卡在这一条，最后全部落到 `validator_exhausted max_rounds`（2026-12-01 日志）。
#
# 现在的判定分三档，口径是"这句回复是不是**在说英文**"，不是"有没有字母"：
#   ① 出现常用英文词（hello / sorry / that / you …）——这是真的夹英文；
#   ② 连续 ≥4 个拉丁词 —— 成句了；
#   ③ 拉丁字母占比过半且总数 ≥40 —— 整段英文。
# 同时先剔掉代码、URL、邮箱、文件名、标识符、缩写：那些不是"语言选择"。
ENGLISH_WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
_CODE_SPAN_PATTERN = re.compile(r"```.*?```|`[^`]*`", re.DOTALL)
_INLINE_URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
# 只有路径的下载/媒体链接（没有 http 前缀也算）：`/api/v1/media/files/...?exp=..&sig=..`
# 这类串里的 api/media/exp/sig/attachment 全是机器字段，不是英语。
_MACHINE_PATH_PATTERN = re.compile(r"(?:/[\w.%~+-]+){2,}(?:\?[^\s）)】]*)?")
_FILE_NAME_PATTERN = re.compile(
    r"[\w\u4e00-\u9fff-]+\.(?:docx?|pdf|txt|xlsx?|csv|md|json|png|jpe?g|zip|wav|mp3|pptx?|html?)\b",
    re.IGNORECASE,
)
#: 短引号内的内容算"引用对方的话"，不判语言（整段英文回复不会带引号）。
_SHORT_QUOTE_PATTERN = re.compile(r"[「“\"'][^」”\"']{1,40}[」”\"']")
_RUN_WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
# 常用英文词（非专有名词）。命中即判"夹英文"——这一档专门抓 "hello 我记下了"。
ENGLISH_COMMON_WORDS = frozenset(
    """
    a an the this that these those i i'm i've you you're your yours he she it we they
    me my mine our us them their is are was were be been being am do does did done have has had
    will would can could should may might must shall not no yes ok okay
    and or but if then so because as of at by for from in into on onto to with without about
    what which who whom whose when where why how there here
    hello hi hey thanks thank please sorry dear friend love feel feeling felt
    good bad great nice fine sad happy hard tired lonely lost worried afraid scared
    know think want need like look see say said tell told take give get got make made
    today tomorrow yesterday night morning day time now later soon again still just
    very really much many more most some any all both each every
    it's don't can't won't isn't aren't didn't doesn't couldn't wouldn't shouldn't
    i'll i'd we're we've they're she's he's that's there's let's
    """.split()
)
#: 允许的英文白名单（工具枚举值、常见缩写等）
ENGLISH_WHITELIST = {
    "text",
    "image",
    "voice",
    "link",
    "app",
    "bot",
    "api",
    "url",
    "pdf",
    "doc",
    "docx",
    "csv",
    "xlsx",
    "http",
    "https",
    "www",
    "com",
    "org",
    "net",
    "json",
    "html",
    "markdown",
    "ai",
}


class OutputValidator:
    """输出质量校验器"""

    def _check_save_confirmation(self, ai_reply: str) -> str:
        """回复里不该出现"存/记"这个动作的完成态（应用会另外弹确认）。

        2026-11-30：sp 与技能里原本用**否定式列举**（"不要说'已保存''记好了'"）来禁止，
        结果等于把词教给了模型，实测更爱说。现在改为：提示词只描述行为，这条做**确定性兜底**。
        命中即返回 issue → 走已有的改写路径，而不是拦掉整条回复。
        """
        patterns = (
            r"^\s*记(好|下|住)了",
            r"已经记(好|下|住)",
            r"已(经)?保存",
            r"已经记录",
            r"帮你记(好|下)了",
        )
        for pat in patterns:
            if re.search(pat, ai_reply or ""):
                return "回复开头报了“存/记”的完成态（如“记好了”“记下了”）：不要说这件事存没存好，直接回应他刚说的人或事"
        return ""

    # ── H-06：完成声明必须对得上工具回执 ────────────────────────────
    #: 删除类工具：只有它们会改变"还能不能找回"
    _DELETE_TOOLS = ("delete_memory", "delete_knowledge_collection")
    #: 说"永久/找不回来"的词；说"还能找回"的词
    _IRREVERSIBLE = ("永久", "找不回来", "不可恢复", "彻底删除", "恢复不了")
    _REVERSIBLE = ("30 天", "30天", "还能找回", "可以找回", "能找回来", "能恢复")
    #: 定语例外：这三个字后面接"的/那/这/了"，是在指代旧事，不是本轮声明
    _ATTRIBUTIVE = ("的", "那", "这", "了")
    #: 删除声明：只认"（我/已经/刚刚）……删了/删掉/删除"，
    #: 且后面**不能**跟"的/那/这/了"（「已经删掉的那条」「已经删了的」是引用旧事）
    _DELETE_CLAIM = re.compile(
        r"(?:我|已经|刚刚|刚|刚才)?\s*(?:把它|那条|这条|那条记忆|那篇)?\s*"
        r"(?:删掉|删除|删)了(?!\s*(?:的|那|这))"
    )

    def _this_turn_messages(self, messages: list[AnyMessage]) -> list[AnyMessage]:
        """本轮的消息切片（最后一条真正的用户消息之后；校验反馈消息不算）。

        2026-12-02 修：删除回执的收集原来扫的是**整个会话**，于是 T17 删收藏时
        把 T11 删记忆的 `undoable=true` 回执也捡进来，判"说永久但其实能找回"——
        明明收藏是硬删。回执的语义（undoable）是**逐条**的，不能跨轮混用。
        """
        for idx in range(len(messages) - 1, -1, -1):
            m = messages[idx]
            if getattr(m, "type", "") == "human":
                if "[校验反馈]" in str(getattr(m, "content", "")):
                    continue
                return list(messages[idx:])
        return list(messages)

    def _this_turn_tool_calls(self, messages: list[AnyMessage]) -> list[str]:
        """本轮调用过的工具名。

        2026-12-01 修的坑：原来"从最后一条 human 之后扫"。但校验重写轮会**插入一条
        带 `[校验反馈]` 的 HumanMessage**，于是"本轮"被切成空段——第一轮明明删成功，
        重写轮却判"没调删除工具"，把正确回复判成违规。
        现在从末尾往前扫，遇到**真正的本轮用户消息**才停；反馈消息跳过。
        """
        names: list[str] = []
        for m in self._this_turn_messages(messages):
            for call in getattr(m, "tool_calls", None) or []:
                name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
                if name:
                    names.append(str(name))
        return names

    def _delete_payloads(self, messages: list[AnyMessage]) -> list[dict]:
        """**本轮**删除类工具的返回体（ToolMessage.content 就是 JSON 原文）。"""
        out: list[dict] = []
        for m in self._this_turn_messages(messages):
            if getattr(m, "type", "") != "tool":
                continue
            if str(getattr(m, "name", "")) not in self._DELETE_TOOLS:
                continue
            try:
                data = json.loads(str(getattr(m, "content", "") or "{}"))
            except (ValueError, TypeError):
                continue
            if isinstance(data, dict) and "undoable" in data:
                out.append(data)
        return out

    def _is_recap(self, match: "re.Match[str]", messages: list[AnyMessage]) -> bool:
        """这句"删掉了"是在**回顾旧事**，不是本轮的新声明。

        判据要同时成立（缺一不可，避免给真的假声明开口子）：
          ① 同一句里有回顾标记（之前 / 上次 / 刚才 / 当时 …）；
          ② 更早的轮次里**真的调用过**删除工具。
        事故：T20「一共多少条收藏」的回复里写"之前唯一的一条…那条已经按你说的删掉了"，
        T17 早删过了，但本轮没删 ⇒ 被判"说删了却没删"，随后改写把一句对的回顾改坏。
        """
        if not messages:
            return False
        whole = str(getattr(match, "string", "") or "")
        # 回顾标记按**整段**找，不按单句：实际回复常是
        # 「之前唯一的一条是《睡眠与情绪》……；那条已经按你说的删掉了」——
        # 标记在上一句，声明在下一句。只看同一句会漏（T20 就这么漏的）。
        if not any(m in whole for m in ("之前", "上次", "刚才", "当时", "以前", "早先", "那天", "那次")):
            return False
        turn = self._this_turn_messages(messages)
        earlier = messages[: len(messages) - len(turn)] if turn else messages
        for m in earlier:
            for call in getattr(m, "tool_calls", None) or []:
                name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
                if str(name) in self._DELETE_TOOLS:
                    return True
        return False

    def _check_delete_claims(self, ai_reply: str, messages: list[AnyMessage] | None) -> str:
        """说了"删掉了"，就要真删了；说"永久"，就得真的不可找回。

        来历（A11/A17）：同一个会话里先说"软删，还能找回来"，六轮后说"永久删除，
        找不回来"——两句话互相打脸。根因是模型没有可读的依据，只能自己编。
        现在删除接口会回 `undoable`，所以这条可以确定性判定。
        """
        reply = ai_reply or ""
        if not messages:
            return ""

        # ① 声明"删掉了"，但本轮根本没调删除工具
        # 2026-12-02 修：原来用 `find("已经删")` + 看后一个字。像「已经删掉的那条」
        # 会被后者命中（"掉"不在定语集合里）⇒ 把**引用旧事**判成本轮声明。
        # 现在用一条锚定正则 + 负向先行断言，且只在"没调删除工具"时才判。
        if not any(t in self._DELETE_TOOLS for t in self._this_turn_tool_calls(messages)):
            match = self._DELETE_CLAIM.search(reply)
            if match and not self._is_recap(match, messages):
                return "回复说“删掉了”，但这一轮没有调用删除工具：先真删，再说话"

        payloads = self._delete_payloads(messages)
        if not payloads:
            return ""

        # ② 说"永久/找不回来"，但工具回的是可找回
        if any(p.get("undoable") is True for p in payloads):
            if any(w in reply for w in self._IRREVERSIBLE):
                days = next((p.get("restore_days") for p in payloads if p.get("restore_days")), "")
                tail = f"（{days} 天内还能找回）" if days else ""
                return f"说成“永久删除”了，但这条是可找回的{tail}：按工具的 undoable 说"

        # ③ 说"还能找回"，但工具回的是硬删
        if any(p.get("undoable") is False for p in payloads):
            if any(w in reply for w in self._REVERSIBLE):
                return "说“还能找回”了，但这次是硬删（删了就没了）：按工具的 undoable 说"
        return ""

    #: 完成类措辞（与删除域互补：那管"删"，这管"存/改/关联"）
    _COMPLETION_WORDS = ("存好了", "记下了", "改好了", "改过来了", "关联好了", "导出好了", "已经存", "已存")
    #: 工具失败的两种形态：中间件兜底话术 / LangChain 包装
    _FAILURE_MARKS = ("[工具失败]", "操作遇到问题", "Error invoking tool")

    def _check_failure_claim(self, ai_reply: str, messages: list[AnyMessage] | None) -> str:
        """工具这一轮失败了，回复却报"完成" —— 这是最伤信任的一种失真。

        与第 7 项（禁止报存/记完成态）互补：第 7 项管"别多嘴"，这条管"别说假话"。
        """
        if not messages:
            return ""
        reply = ai_reply or ""
        # 2026-12-02：原来只认"存/记/改/关联/导出"这几类完成态，漏了**删除**。
        # 于是"删掉了"配一次失败的 delete_memory 两个检查都不管：
        # 第 8 项只看"有没有调删除工具"（调了，失败不算），第 9 项看词表（没有"删"）。
        # 这正是最伤信任的一种。删除声明与完成词表一样，属于"宣称事情办成了"。
        if not any(w in reply for w in self._COMPLETION_WORDS) and not self._DELETE_CLAIM.search(reply):
            return ""
        # 只看本轮（末尾往前，遇到真正的用户消息即停；反馈消息跳过）
        failed: list[str] = []
        for m in reversed(messages):
            if getattr(m, "type", "") == "human":
                if "[校验反馈]" in str(getattr(m, "content", "")):
                    continue
                break
            # 2026-12-02 修：中间件会把失败 ToolMessage 的正文**替换**成四类话术，
            # 而话术里不含文本标记 ⇒ 只看正文的话这条规则永不触发（审计 A5）。
            # 改为优先读结构化标记，文本标记仅兼容旧数据。
            if getattr(m, "type", "") == "tool" and (
                getattr(m, "status", "") == "error"
                or bool((getattr(m, "additional_kwargs", None) or {}).get("tool_failed"))
                or any(k in str(getattr(m, "content", "")) for k in self._FAILURE_MARKS)
            ):
                failed.append(str(getattr(m, "name", "") or "工具"))
        if not failed:
            return ""
        # 2026-12-02（H-06 调研）：原来"任意工具失败 + 任意完成词"就算违规，
        # 于是一条失败的空结果检索会让"记下了"被判假。现在把**声明绑定到工具**：
        # 说"存好了"只和写记忆类工具对账；说"删掉了"只和删除类对账。
        claimed = self._claim_targets(reply)
        if claimed and not (set(failed) & claimed):
            return ""
        name = failed[0]
        return f"{name} 这一轮没成功，回复却说完成了：如实说没成，别报成功"

    #: 完成词 → 对应工具。没命中任何一类就不判（宁漏不错杀）。
    _CLAIM_TOOLS: tuple[tuple[tuple[str, ...], frozenset[str]], ...] = (
        (("存好了", "已存", "已经存"), frozenset({"save_memory", "save_knowledge_collection"})),
        (("记下了",), frozenset({"save_memory", "record_person"})),
        (("改好了", "改过来了"), frozenset({"update_memory_summary"})),
        (("关联好了",), frozenset({"link_memory_to_collection"})),
        (("导出好了",), frozenset({"export_knowledge_collections"})),
    )

    def _claim_targets(self, reply: str) -> set[str]:
        """回复里"宣称完成"的那些动作，对应哪些工具。"""
        targets: set[str] = set()
        for words, tools in self._CLAIM_TOOLS:
            if any(w in reply for w in words):
                targets |= tools
        if self._DELETE_CLAIM.search(reply):
            targets |= set(self._DELETE_TOOLS)
        return targets

    def _check_empathy(self, ai_reply: str, messages: list[AnyMessage] | None) -> str:
        """共情校验：拿不到用户原话就跳过；backend 不可用也跳过（不能因守护挂掉拦住回复）。

        判定逻辑只在 backend 的 `app.domain.guard.empathy`（单一真源），这里只负责
        "把它变成一条可重写的 issue" —— 这样重写发生在 agent 内部，用户看不到拦截。
        """
        user_text = ""
        for msg in reversed(list(messages or [])):
            role = getattr(msg, "type", "") or getattr(msg, "role", "")
            if role in ("human", "user"):
                content = getattr(msg, "content", "")
                user_text = content if isinstance(content, str) else str(content)
                break
        if not (user_text or "").strip() or not (ai_reply or "").strip():
            return ""
        try:
            from clients.backend_client import get_backend_client
            from yishu.context import request_context

            ctx = request_context.get()
            user_id = str(getattr(ctx, "user_id", "") or "")
            if not user_id:
                return ""
            resp = get_backend_client().request(
                "POST",
                "/api/v1/guard/empathy",
                json_body={"user_text": user_text[:4000], "reply_text": ai_reply[:8000]},
                user_id=user_id,
            )
            data = resp.data if isinstance(resp.data, dict) else {}
        except Exception:  # noqa: BLE001 —— 守护不可用一律跳过，绝不因此拦回复
            return ""
        if data.get("status") != "needs_rewrite":
            return ""
        if data.get("hard"):
            # 安全类（禁语/评判/诊断）由 backend 直接拦，不在这里改写。
            return ""
        from yishu.observability import log_event

        codes = ",".join(data.get("codes") or [])
        fix = data.get("suggested_fix") or ""

        # 热路径上**不调 LLM judge**：实测一次 judge 4.3–4.6s（首调 11.6s），
        # 而互动体验的预算在百毫秒级；给每一轮都挂一个秒级调用不划算。
        # judge 保留给离线评估（见 `_judge_empathy`），这里改用**高精度触发**：
        # 只有"回复极短 且 与用户原话零实字重合"才算冷，宁可漏，不可错杀。
        # 阈值与 backend 同口径（≥3 个实字重合才算"提到了他说的事"）。
        # 不能"非空即放行"：只撞上一个"天"字就会把"记好了。今天早点休息"放过去（实测）。
        shared = _content_chars(user_text) & _content_chars(ai_reply)
        if len(shared) >= 3 or len(ai_reply) > _EMPATHY_SHORT_REPLY_CHARS:
            log_event(
                "empathy_soft_skip",
                codes=codes,
                shared=len(shared),
                reply_len=len(ai_reply),
            )
            return ""
        return f"回复没有接住对方说的事（{codes}）：{fix}"

    def validate(
        self,
        ai_reply: str,
        messages: list[AnyMessage] | None = None,
    ) -> tuple[bool, str]:
        """
        校验 Agent 输出质量

        :param ai_reply: AI 的最终文本回复
        :param messages: 完整消息列表（用于检查重复工具调用）
        :return: (passed, issues) 通过返回 (True, "")，不通过返回 (False, 具体问题描述)
        """
        issues: list[str] = []
        if len(re.findall(r"[？?]+", ai_reply)) > 1:
            issues.append("有多个问句：保留必要的安全提示和一个最重要的问题，其他追问省略。")

        # 1. 格式合规性检查
        fmt_issue = self._check_format_compliance(ai_reply)
        if fmt_issue:
            issues.append(fmt_issue)

        # 2. 分类合法性检查
        cat_issue = self._check_category(ai_reply)
        if cat_issue:
            issues.append(cat_issue)

        # 3. 重复工具调用检查
        if messages:
            dup_issue = self._check_duplicate_tool_calls(messages)
            if dup_issue:
                issues.append(dup_issue)

        # 4. 能力边界检查（禁止输出代码/SQL）
        boundary_issue = self._check_capability_boundary(ai_reply)
        if boundary_issue:
            issues.append(boundary_issue)

        # 5. 语言限制检查（禁止使用英文回复）
        lang_issue = self._check_language(ai_reply)
        if lang_issue:
            issues.append(lang_issue)

        # 6. 共情校验（温度类；命中则触发一次重写，而不是让后端拦掉整条回复）
        empathy_issue = self._check_empathy(ai_reply, messages)
        if empathy_issue:
            issues.append(empathy_issue)

        # 7. 不许报"存/记"的完成态（确定性规则，不依赖模型自觉）
        confirm_issue = self._check_save_confirmation(ai_reply)
        if confirm_issue:
            issues.append(confirm_issue)

        # 8. 删除声明必须与工具回执对得上（H-06：A11/A17 那一类"嘴上说删了"）
        delete_issue = self._check_delete_claims(ai_reply, messages)
        if delete_issue:
            issues.append(delete_issue)

        # 9. 工具失败却报完成（H-06 的另一半）
        failure_issue = self._check_failure_claim(ai_reply, messages)
        if failure_issue:
            issues.append(failure_issue)

        # 10. 回复形态（P-05）：超长由 validator 判并触发改写，不靠模型自觉
        shape_issue = self._check_reply_shape(ai_reply)
        if shape_issue:
            issues.append(shape_issue)

        if issues:
            issue_text = "；".join(issues)
            logger.warning(f"输出校验未通过: {issue_text}")
            return False, issue_text

        logger.info("输出校验通过")
        return True, ""

    def _check_reply_shape(self, text: str) -> str:
        """P-05：只拦"明显跑飞"的长回复（800 字 / 12 句，工程阈值）。

        为什么放在 validator 而不是 sp：sp 里写"短一点"是请求，模型可以不听；
        这里是**确定性兜底**——命中就走已有的"只改写这句话"路径，不重跑工具链。
        只做长度，不做"能不能列清单"：陪伴/办事两种模式的形态不同，validator
        拿不到模式，硬判会误伤"记忆概览"这类合法列表。
        """
        if not text:
            return ""
        chars = len(text)
        sentences = len(re.findall(r"[。！？!?]+", text))
        if chars > _MAX_REPLY_CHARS or sentences > _MAX_REPLY_SENTENCES:
            return f"{_SHAPE_MARKER}（{chars} 字 / {sentences} 句）：压到 3–5 句以内，先给结论，删掉解释和重复"
        return ""

    def _check_format_compliance(self, text: str) -> str:
        """检查回复中是否包含禁展示字段"""
        for pattern, field_name in FORBIDDEN_PATTERNS:
            if re.search(pattern, text):
                return f"请把回复里的{field_name}去掉，换成用户看得懂的标题或时间"
        return ""

    def _check_category(self, text: str) -> str:
        """检查分类是否在合法枚举范围内"""
        # 匹配 "分类：xxx" 或 "分类: xxx"
        match = re.search(r"分类[：:]\s*(\S+)", text)
        if not match:
            return ""  # 没有分类不强制报错（可能是搜索/闲聊场景）

        category = match.group(1).strip()
        # 去掉可能的 | 分隔符
        category = category.split("|")[0].strip()

        if category not in VALID_CATEGORIES:
            return f"分类「{category}」不在合法枚举范围内"
        return ""

    def _check_duplicate_tool_calls(self, messages: list[AnyMessage]) -> str:
        """检查是否重复调用了同一工具存同一条内容"""
        # 收集所有 save_memory 和 save_knowledge_collection 的调用
        save_calls: list[str] = []
        for msg in messages:
            if isinstance(msg, AIMessage) and msg.tool_calls:
                for tc in msg.tool_calls:
                    name = tc.get("name", "")
                    if name in ("save_memory", "save_knowledge_collection"):
                        # 提取 content 参数作为唯一标识
                        args = tc.get("args", {})
                        content = args.get("content", "")
                        if content:
                            call_key = f"{name}:{content[:50]}"
                            if call_key in save_calls:
                                return f"重复调用了 {name} 保存相同内容，请勿重复保存"
                            save_calls.append(call_key)
        return ""

    def _check_capability_boundary(self, text: str) -> str:
        """检查是否输出了代码块/SQL/编程内容，超出能力边界"""
        # 检测代码块（```python, ```sql 等）
        if CODE_BLOCK_PATTERN.search(text):
            return (
                "回复中包含代码块，超出能力边界。"
                "你是记忆助手，不是编程工具。"
                "请拒绝此类请求，引导用户回到记忆/收藏功能。"
            )
        # 检测SQL语句
        if SQL_PATTERN.search(text):
            return (
                "回复中包含SQL语句，超出能力边界。"
                "你是记忆助手，不是数据库工具。"
                "请拒绝此类请求，引导用户回到记忆/收藏功能。"
            )
        return ""

    def _check_language(self, text: str) -> str:
        """检查回复是不是**在用英文说**（不是"有没有字母"）。

        三档判定（任一命中即违规）：
          ① 出现常用英文词（hello / sorry / that / you …）；
          ② 连续 ≥4 个拉丁词（成句）；
          ③ 拉丁字母 ≥40 且占全部字母的一半以上（整段英文）。
        判定前剔除代码、URL、邮箱、文件名、标识符、全大写缩写与短引文。

        为什么改成这样：旧规则 `[a-zA-Z]{3,}` 把 `体检报告.docx`、`example.com`、
        人名品牌全判成英文。重写只能改措辞，改不掉"用户自己说的文件名"，
        于是那一轮永远修不好，白烧一次改写调用，还把状态记成 max_rounds。
        """
        issue = "这段回复里夹了英文，请用中文重写一遍；人名、产品名这类专有名词照原样保留。"
        cleaned = _CODE_SPAN_PATTERN.sub(" ", text or "")
        # 顺序有意义：先剥整条链接（含 query），再剥裸文件名。
        # 反过来会把 `.../def.txt?exp=..` 的文件名先删掉，留下 `?exp=..&sig=..`
        # 一堆机器字段被当成英文（T19 就是这么误杀的）。
        cleaned = _INLINE_URL_PATTERN.sub(" ", cleaned)
        cleaned = _MACHINE_PATH_PATTERN.sub(" ", cleaned)
        cleaned = _EMAIL_PATTERN.sub(" ", cleaned)
        cleaned = _FILE_NAME_PATTERN.sub(" ", cleaned)
        cleaned = _SHORT_QUOTE_PATTERN.sub(" ", cleaned)

        run: list[str] = []
        for match in _RUN_WORD_PATTERN.finditer(cleaned):
            word = match.group(0)
            start = match.start()
            prev_char = cleaned[start - 1] if start else ""
            # 文件名后缀 / 标识符 / 路径片段：紧跟在 . / @ / - / _ 后面，不算语言
            # 注意 `prev_char and ...`：空串是任何字符串的子串，少了它句首的词会被全部跳过
            if prev_char and prev_char in ".@-_/\\":
                run = []
                continue
            token = word.strip("'’-").lower()
            if len(token) < 2 or token in ENGLISH_WHITELIST:
                run = []
                continue
            # 全大写缩写（PDF / API / JSON）与含数字的版本号（V4 / CX380）不是语言选择
            if word.isupper() and len(word) <= 6:
                run = []
                continue
            if any(ch.isdigit() for ch in word):
                run = []
                continue
            if token in ENGLISH_COMMON_WORDS:
                return issue
            run.append(token)
            if len(run) >= 4:
                return issue
        latin = len(re.findall(r"[A-Za-z]", cleaned))
        cjk = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
        if latin >= 40 and latin > (latin + cjk):
            return issue
        return ""


def _salvage_partial_reply(agent, config) -> tuple[str, list] | tuple[None, None]:
    """从 checkpoint 里捞回「最后一条有文本的 AI 回复」。

    撞 `recursion_limit` 时对话通常已经产生了可用回复（工具链跑了几轮），
    直接把异常抛出去等于把这段回复与已完成的副作用一起丢掉。用它兜底，
    取不到就返回 `(None, None)` 由调用方决定重抛。
    """
    try:
        state = agent.get_state(config)
    except Exception:  # noqa: BLE001 —— 取不到就交还调用方重抛
        return None, None
    messages = list((state.values or {}).get("messages") or [])
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            text = msg.content if isinstance(msg.content, str) else ""
            if text.strip():
                return text, messages
    return None, None


def _history_seed() -> list:
    """从本轮上下文取 backend 传来的历史，转成 LangChain 消息（仅文本）。

    为什么需要它：模型看到的历史主要在 checkpointer 里。checkpoint 一丢
    （首轮 agent 挂了、DB 抖动降级、运维清理），界面上的历史还在，
    模型却像失忆——而 `chat_messages` 里躺着完整的对话。
    这里把业务表的历史当作**最后一道兜底**。
    """
    try:
        from yishu.context import request_context

        ctx = request_context.get()
        raw = getattr(ctx, "extra", {}).get("history") if ctx else None
    except Exception:  # noqa: BLE001 —— 取不到历史不能影响主流程
        return []
    if not isinstance(raw, list):
        return []
    from langchain_core.messages import AIMessage, HumanMessage

    out: list = []
    for item in raw[-40:]:  # 最多 40 条，再长就交给压缩那套处理
        if not isinstance(item, dict):
            continue
        text = str(item.get("content") or "").strip()
        if not text:
            continue
        role = str(item.get("role") or "").strip()
        out.append(AIMessage(content=text) if role == "assistant" else HumanMessage(content=text))
    return out


def _input_messages(current_agent, config, input_content: str) -> list:
    """本轮送进图的消息：图里已有历史就只送这一句，图是空的才播种。

    守卫很关键：播种只允许发生在**状态为空**时。否则每轮都会把历史再插一遍，
    模型会看到双份对话——那比失忆更糟。
    """
    from langchain_core.messages import HumanMessage

    seed = _history_seed()
    if not seed:
        return [HumanMessage(content=input_content)]
    try:
        state = current_agent.get_state(config)
        existing = (getattr(state, "values", None) or {}).get("messages") or []
    except Exception:  # noqa: BLE001 —— 读不到状态就不播种，宁可不补也不重复
        return [HumanMessage(content=input_content)]
    if existing:
        return [HumanMessage(content=input_content)]
    from yishu.observability import log_event

    log_event("context_history_seeded", round=len(seed), note="checkpoint 为空，用业务表历史播种")
    return [*seed, HumanMessage(content=input_content)]


def _budget_summary() -> dict:
    """本轮的运行预算实况；导入放函数内，避免 agents 与 utils 循环依赖。"""
    try:
        from agents.run_budget import current

        b = current()
        return b.summary() if b else {}
    except Exception:  # noqa: BLE001
        return {}


def run_agent_with_validation(
    agent,
    query: str,
    config: dict,
    max_rounds: int | None = None,
) -> dict:
    """
    带输出校验的 Agent 运行器

    流程：
    1. 调用 Agent 生成回复
    2. 校验器检查输出质量
    3. 不通过 → 带着反馈重新生成（最多 max_rounds 轮）
    4. 通过或达到上限 → 返回结果

    :param agent: LangChain Agent 实例
    :param query: 用户输入
    :param config: Agent 配置（含 thread_id 等）
    :param max_rounds: 最大重试轮数；None = 读 `AGENT_MAX_ROUNDS`（默认 2，
        环境变量可覆盖回旧行为设 3）
    :return: Agent 最终执行结果（附带 `_diag` 诊断字段，供上层埋点与耗时归因）
    """
    import time

    from langgraph.errors import GraphRecursionError

    from yishu.observability import log_event, timed

    if max_rounds is None:
        max_rounds = _env_int("AGENT_MAX_ROUNDS", 2)
    # 夹紧到 >= 1（2026-10-05 修复）：`for round_num in range(1, max_rounds + 1)`
    # 在 max_rounds<=0 时**一次都不执行**，循环尾的 `return _finish(result, ...)`
    # 于是引用从未绑定的 `result` ⇒ `UnboundLocalError` ⇒ 整个请求 500。
    # 实测复现：`AGENT_MAX_ROUNDS=0 python -c "run_agent_with_validation(...)"`
    # → UnboundLocalError: cannot access local variable 'result'。
    # 配错一个环境变量就让对话全挂，且日志里只有一行看不懂的 UnboundLocalError，
    # 比"少校验一轮"糟糕得多；夹紧后最坏也只是回到单轮（既有默认行为）。
    try:
        max_rounds = int(max_rounds)
    except (TypeError, ValueError):
        max_rounds = 2
    if max_rounds < 1:
        log_event(
            "validator_rounds_clamped",
            level=logging.WARNING,
            requested_rounds=max_rounds,
            applied_rounds=1,
        )
        max_rounds = 1

    validator = OutputValidator()
    feedback = None
    started = time.perf_counter()
    # 延迟预算（2026-10-04）：宁可返回不完美文本，也不让用户干等。
    # 原实现无预算，一轮不理想就可能再等 30~60 秒。
    try:
        budget_s = float(os.getenv("AGENT_VALIDATOR_BUDGET_S", "20"))
    except (TypeError, ValueError):
        budget_s = 20.0
    # 诊断计数：用于回答"时间花在哪"（LLM 调了几次 / 工具调了几次 / 校验重跑几轮）
    llm_calls = 0
    tool_calls = 0
    rounds_used = 0
    tool_dist: dict[str, int] = {}
    # 已见消息数：用于只统计本轮新增（checkpointer 会把历史消息一并带回）
    usage_total = {"tokens_in": 0, "tokens_out": 0, "tokens_total": 0}
    exhausted_reason = ""

    def _finish(result: dict, status: str, issues: str | None = None) -> dict:
        result["_diag"] = {
            "rounds": rounds_used,
            "llm_calls": llm_calls,
            "tool_calls": tool_calls,
            "tool_dist": dict(tool_dist),
            "validator_rounds": max(rounds_used - 1, 0),
            "agent_ms": int((time.perf_counter() - started) * 1000),
            "usage": dict(usage_total),
            "status": status,
            # H-01/H-09：本轮的终止预算实况（调了几次工具、是否被拦、耗时）
            "budget": (_budget_summary()),
        }
        # 结构化附加（cards/chips/evidence）：与流式版**同一实现**（build_reply_meta），两端形态必须一致
        messages = result.get("messages") or []
        result["_meta"] = build_reply_meta(messages)
        _apply_receipts(query, messages)
        # T28：final 事件新增 evidence 字段（`cite_as` + `evidence_id` + 原文片段）。
        result["evidence"] = list(result["_meta"].get("evidence") or [])
        return result

    for round_num in range(1, max_rounds + 1):
        rounds_used = round_num
        # 重试轮换用**无工具 agent**：目的只是让 LLM 按反馈重写回复文本。
        # 带工具重试 = 再跑一遍完整工具链（实测又调 16~28 次工具、写库副作用、
        # 数十秒）。无工具后成本降到「一次纯文本生成」，副作用归零。
        use_tools = round_num == 1
        if use_tools:
            current_agent = agent
        else:
            try:
                from agents.agent import build_agent_no_tools

                current_agent = build_agent_no_tools()
            except Exception as exc:  # noqa: BLE001 —— 拿不到就退回带工具 agent
                log_event(
                    "no_tools_agent_unavailable",
                    level=logging.WARNING,
                    exc_type=type(exc).__name__,
                )
                current_agent = agent

        log_event(
            "validator_round_start",
            round=round_num,
            max_rounds=max_rounds,
            has_feedback=feedback is not None,
            tools_enabled=use_tools,
        )

        # 构造输入：第2轮起附带校验反馈
        if feedback:
            input_content = (
                f"{query}\n\n"
                f"[校验反馈] 上一次回复存在以下问题：{feedback}。"
                f"请修正这些问题后重新回复用户，不要提及校验过程。"
            )
        else:
            input_content = query

        # 调用 Agent（耗时/token/工具数在此归因）
        try:
            with timed("agent_invoke", log_ok=False, round=round_num) as t:
                result = current_agent.invoke(
                    {"messages": _input_messages(current_agent, config, input_content)},
                    config,
                )
        except GraphRecursionError as exc:
            # 兜底而不是让它冒成 500（2026-10-05）：撞 recursion_limit 时对话里
            # **通常已经有可用的 AI 回复**（工具链跑了几轮，回复在最后一条
            # AIMessage 里）。直接抛异常等于把这段回复和已完成的副作用一起丢掉，
            # 用户侧表现为「一句话反复重发都是同一个错」。
            # 这里取回最后一条有文本的 AIMessage 作为回复，并把「本轮未正常收尾」
            # 显式记进结构化日志——宁可返回不完整的结果，也不让整轮对话报废。
            log_event(
                "agent_recursion_exhausted",
                level=logging.WARNING,
                round=round_num,
                exc_detail=str(exc)[:120],
            )
            salvaged = _salvage_partial_reply(current_agent, config)
            if salvaged and salvaged[0]:
                reply_text, messages = salvaged
                log_event("agent_partial_reply_salvaged", round=round_num, reply_len=len(reply_text))
                return _finish({"messages": messages}, "recursion_salvaged")
            raise
        llm_calls += 1
        round_messages = result.get("messages", [])
        # ⚠️ 只统计**本轮新增**的消息：`result["messages"]` 是累积的
        # （checkpointer 会把历史一起带回）。2026-10-04 连踩两次：
        #   ① 跨轮累加 ⇒ 只存 1 条记忆却报 tool_calls=40；
        #   ② 用 prev_msg_count（从 0 起）⇒ 同一 thread 第二次请求时
        #      把 checkpointer 里的历史全算进来（报 24 次，大部分是历史）。
        # 正确切分点 = **本轮最后一条 human 消息**之后的所有消息。
        new_messages = _messages_since_last_human(round_messages)
        # token 必须按同一把尺子切：只算本轮新增的 AI 消息（见 _accumulate_usage）
        _accumulate_usage(usage_total, new_messages)
        round_tool_calls = _count_tool_messages(new_messages)
        tool_calls += round_tool_calls
        for tool_name, n in tool_call_distribution(new_messages).items():
            tool_dist[tool_name] = tool_dist.get(tool_name, 0) + n
        log_event(
            "agent_invoke_done",
            **{k: v for k, v in t.fields.items() if k != "stage"},
            round_tool_calls=round_tool_calls,
            tool_calls=tool_calls,
            tool_dist=tool_dist,
            msg_total=len(round_messages),
        )

        # 获取最后一条 AI 消息
        messages = round_messages
        if not messages:
            log_event("validator_empty_messages", level=logging.WARNING, round=round_num)
            logger.warning("Agent 返回空消息")
            return _finish(result, "empty_messages")

        ai_reply = ""
        last_msg = messages[-1]
        if hasattr(last_msg, "content"):
            ai_reply = last_msg.content if isinstance(last_msg.content, str) else str(last_msg.content)

        # 校验
        passed, issues = validator.validate(ai_reply, messages)

        if passed:
            log_event("validator_pass", round=round_num, reply_len=len(ai_reply))
            return _finish(result, "passed")

        feedback = issues
        # 只记长度与首条原因片段，不记回复正文
        elapsed_s = time.perf_counter() - started
        budget_left = budget_s - elapsed_s
        # 分级：只有「纯输出形态问题」才值得重试；**重复工具调用不可重试**
        # （记忆已写入，重跑只会再写一次并再次失败——实测这正是 30~60s 的来源）。
        retryable, reason = _classify_issues(issues)
        # **不再整轮重跑**。LangGraph 容错文档明确：重试会把整个节点重跑一遍，
        # "does not make external side effects happen exactly once" —— 我们的
        # save_memory / record_person 都在 agent 图里执行，整轮重跑 = 副作用重放。
        # 质量类问题只需要重写**这句话**，不需要重放工具链，所以 will_retry 恒为 False，
        # 真正的补救在下面 `_rewrite_reply_only`（独立预算、无副作用）。
        will_retry = False
        log_event(
            "validator_fail",
            level=logging.WARNING,
            round=round_num,
            issues=issues[:120],
            issues_len=len(issues),
            reply_len=len(ai_reply),
            retryable=retryable,
            reason=reason,
            elapsed_s=int(elapsed_s),
            budget_left_s=int(budget_left),
            will_retry=will_retry,
        )
        logger.warning(f"第{round_num}轮校验未通过: {issues}")

        # 任何"可重试"的质量问题（形态/语言/共情/措辞）都只改写这一句：
        # 独立预算、不碰工具、失败就退回原回复。
        if retryable and round_num >= 1:
            rewritten = _rewrite_reply_only(str(query), ai_reply, issues)
            if rewritten:
                passed2, issues2 = validator.validate(rewritten, messages)
                if passed2:
                    # 用改写结果替换最后一条 AI 消息（下游按 messages 取文本）
                    try:
                        last_msg.content = rewritten
                    except Exception:  # noqa: BLE001 —— 消息不可变时退回复制
                        pass
                    log_event(
                        "empathy_rewrite_ok",
                        round=round_num,
                        before_len=len(ai_reply),
                        after_len=len(rewritten),
                    )
                    return _finish(result, "empathy_rewritten")
                log_event(
                    "empathy_rewrite_still_fails",
                    level=logging.WARNING,
                    round=round_num,
                    issues=issues2[:100],
                )

        if not will_retry:
            if not retryable:
                exhausted_reason = f"terminal:{reason}"
            elif budget_left <= _MIN_RETRY_BUDGET_S:
                exhausted_reason = "budget_exhausted"
            else:
                # 2026-12-02 之前这里无条件写 max_rounds，于是"改写一次仍不合格"
                # 也被记成轮数用尽——排查时被这个标签带偏（实际根因是语言校验
                # 把文件名/URL 误杀）。标签要指向**真实发生的动作**。
                exhausted_reason = f"rewrite_failed:{reason}"
            break

    # 达到上限/预算/不可重试，返回最后一次结果
    log_event(
        "validator_exhausted", level=logging.WARNING, max_rounds=max_rounds, reason=exhausted_reason or "max_rounds"
    )
    logger.warning("校验未通过但停止重试（%s），输出最后一次结果", exhausted_reason or "max_rounds")
    return _finish(result, "rounds_exhausted" if not exhausted_reason else exhausted_reason)


def _env_int(key: str, default: int) -> int:
    import os

    try:
        return int(os.getenv(key, "").strip() or default)
    except (TypeError, ValueError):
        return default


def _messages_since_last_human(messages: list) -> list:
    """返回「本轮」的消息切片：从**最后一条 human 消息**之后到末尾。

    为什么不用长度差：checkpointer 会把历史一起带回，而一次 invoke 之前
    我们拿不到历史的准确长度（也不该去猜）。最后一条 human 消息一定是本轮
    入口（`agent.invoke({"messages": [HumanMessage(...)]})`），
    它之后的全部消息都属本轮——这是唯一可靠的切分点。
    """
    if not messages:
        return []
    last_human = -1
    for idx, m in enumerate(messages):
        if getattr(m, "type", "") == "human":
            last_human = idx
    return messages[last_human + 1 :] if last_human >= 0 else list(messages)


def _tool_call_ids_answered(messages: list) -> set[str]:
    """哪些 tool_call 已经有结果了（按 id 对齐）。"""
    ids: set[str] = set()
    for m in messages or []:
        if getattr(m, "type", "") == "tool":
            cid = getattr(m, "tool_call_id", None)
            if cid:
                ids.add(str(cid))
    return ids


def _iter_proposed_calls(messages: list):
    for m in messages or []:
        for tc in getattr(m, "tool_calls", None) or []:
            if isinstance(tc, dict):
                yield str(tc.get("id") or ""), tc.get("name")
            else:
                yield str(getattr(tc, "id", "") or ""), getattr(tc, "name", None)


def _count_tool_messages(messages: list) -> int:
    """数一次**真实发生**的工具调用次数（用于耗时归因）。

    2026-12-01 发现的老 bug：原实现既数 `ToolMessage`、又数 `AIMessage.tool_calls`，
    一次调用被数了**两遍**——日志里"tool_calls=6"其实只有 3 次。所有引用过
    这个数字的判断（"单轮 40 次调用"之类）都要重新看。
    现在按 id 对齐：有结果只算一次；**提议了但没有结果的**也补算一次
    （被预算拦下、或图提前终止的那些）。
    """
    answered = _tool_call_ids_answered(messages)
    count = sum(1 for m in messages or [] if getattr(m, "type", "") == "tool")
    for cid, _name in _iter_proposed_calls(messages):
        if cid and cid in answered:
            continue
        count += 1
    return count


def tool_call_distribution(messages: list) -> dict[str, int]:
    """按工具名统计调用次数。

    2026-10-04 实测发现单轮对话有 **40 次**工具调用（远超 13 个工具的预期），
    是 27s 延迟的主因。光看总数不知道是哪个工具在循环，必须按名字拆开。
    """
    answered = _tool_call_ids_answered(messages)
    # tool_call_id → 工具名：拦截/失败的 ToolMessage 往往没有 name 字段，
    # 只能从对应 AIMessage.tool_calls 回填（审计 P2-7）
    id2name: dict[str, str] = {}
    for _cid, _name in _iter_proposed_calls(messages):
        if _cid and isinstance(_name, str):
            id2name[_cid] = _name
    dist: dict[str, int] = {}
    for m in messages or []:
        name = getattr(m, "name", None)
        if getattr(m, "type", "") == "tool":
            if not isinstance(name, str) or not name:
                cid = str(getattr(m, "tool_call_id", "") or "")
                name = id2name.get(cid)
        if getattr(m, "type", "") == "tool" and isinstance(name, str) and name:
            dist[name] = dist.get(name, 0) + 1
    # 只补算"提议了但没有结果"的，避免同一次调用被数两遍
    for cid, tc_name in _iter_proposed_calls(messages):
        if cid and cid in answered:
            continue
        if isinstance(tc_name, str):
            dist[tc_name] = dist.get(tc_name, 0) + 1
    return dist


def _accumulate_usage(total: dict, result: dict | list) -> None:
    """把**本轮新增**的 token 用量累加进总量，并同步记进单轮预算。

    2026-12-02 修两个错：
      ① 原来只取**最后一条** AI 消息：一轮工具循环里有 2~4 次模型调用，
         只有最后一次被记进 token ⇒ 成本被低估（H-09 的成本指标直接失真）；
      ② 从来没人把 usage 交给 `RunBudget` ⇒ H-01 的第四类上限（成本/token）
         写了也没有数据可用。
    """
    from yishu.observability import extract_usage

    messages = result.get("messages") if isinstance(result, dict) else result
    delta: dict[str, int] = {}
    cost = 0.0
    cost_known = False
    for m in messages or []:
        if getattr(m, "type", "") != "ai":
            continue
        for k, v in extract_usage(m).items():
            delta[k] = delta.get(k, 0) + int(v or 0)
        meta = getattr(m, "response_metadata", None) or {}
        value = meta.get("cost_usd") if isinstance(meta, dict) else None
        if isinstance(value, (int, float)):
            cost += float(value)
            cost_known = True
    if not delta and not cost_known:
        return
    for k, v in delta.items():
        total[k] = total.get(k, 0) + v
    try:
        from agents.run_budget import current

        budget = current()
        if budget is not None:
            budget.record_usage(
                delta.get("tokens_in", 0),
                delta.get("tokens_out", 0),
                delta.get("tokens_total", 0),
                cost if cost_known else None,
            )
    except Exception:  # noqa: BLE001 —— 记账失败不能影响对话
        pass


# ═══════════════════════════════════════════════════════════════════════════════
# 流式运行器（AG6 余项 · 2026-10-09）
#
# 与同步版 `run_agent_with_validation` 的关系：**同一套校验口径**（同一 OutputValidator、
# 同一 `_classify_issues` 分级、同一预算/轮数夹紧），差别只在「第 1 轮用 `.stream()` 边出边推」。
#
# 为什么**必须**复用同一套口径而不是另写一份：同步版的两条不可退让行为
#   ① 重复工具调用**不可重试**（记忆已写入，重跑只会再写一次）；
#   ② 预算耗尽不再重试（宁可返回不完美文本，也不让用户干等）
# 是踩过坑得来的（见本文件上方注释）。流式版若自建口径，两条都会静默失效。
#
# ⚠️ 与同步版的一个**刻意差异**：校验发生在**流之后**。也就是说预览可能先于校验推送
# 出去（被拦文本的"泄漏窗口"）。三道处置（缺一不可）：
#   · 上游（backend）对预览串做**规则层**门控（screen_generated(deep=False)），
#     规则层命中即中断流——已推送的前缀必然是过了规则层的；
#   · 客户端预览**带"生成中"水印**，终稿事件到达后**整体替换**（不是追加）；
#   · 终稿仍走**完整链路**（规则层 + LLM 级）护栏，未过审 ⇒ 不落库、不返回（CHAT_004）。
# ═══════════════════════════════════════════════════════════════════════════════


def _chunk_text(chunk: Any) -> str:
    """取流式分片的**正文**文本（跳过 tool_call 空分片与思维链）。

    为什么不取 `additional_kwargs`：百炼/DeepSeek 的思维链落在
    `additional_kwargs["reasoning_content"]`（部分版本叫 `thinking`）——它是模型的内部
    推理过程，**不得**进用户预览：既是隐私面（可能复述记忆正文），也是体验噪音
    （用户看到大段自我盘算）。只推 `content`。
    """
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # 多模态内容块：只拼 text 块
        parts = [b.get("text", "") for b in content if isinstance(b, dict)]
        return "".join(p for p in parts if p)
    return ""


def _tool_events_from_update(payload: Any) -> list[dict[str, str]]:
    """从 `stream_mode="updates"` 的更新块里抽工具状态事件（started/done）。

    形态：`{node_name: {"messages": [AIMessage(tool_calls=[...]) | ToolMessage]}}`。
    **不假设节点名**（"model"/"tools"/"agent" 随 langchain 版本变），只认消息本身——
    节点名是内部实现，靠它做判断等于把版本升级变成故障。
    """
    events: list[dict[str, str]] = []
    if not isinstance(payload, dict):
        return events
    for _node, update in payload.items():
        if not isinstance(update, dict):
            continue
        msgs = update.get("messages")
        if not isinstance(msgs, (list, tuple)):
            continue
        for msg in msgs:
            for tc in getattr(msg, "tool_calls", None) or []:
                name = tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", "")
                events.append({"phase": "started", "name": str(name or "")})
            if getattr(msg, "type", "") == "tool":
                events.append({"phase": "done", "name": str(getattr(msg, "name", "") or "")})
    return events


def _last_ai_text(messages: list) -> str:
    """取最后一条**有正文**的 AI 消息（同 `_salvage_partial_reply` 的取值口径）。"""
    for msg in (messages or [])[::-1]:
        if isinstance(msg, AIMessage):
            text = msg.content if isinstance(msg.content, str) else ""
            if text.strip():
                return text
    return ""


# 卡片标题最大字数（超出截断加省略号）。20~24 字是手机卡片一行半的容量，
# 再长会把卡片撑成两行、横滑组看起来像列表；完整正文仍在 chat_messages.content 里（不丢）。
_MAX_CARD_TITLE = 22


def _clip(text: str, limit: int = _MAX_CARD_TITLE) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


def _tool_json(content: object) -> dict:
    """ToolMessage 内容是 JSON 字符串时解析为 dict（否则 `{}`）。

    `save_memory` 成功分支返回 `json.dumps({success, memory_id, category, mood, topics, …})`
    （见 tools/memory_tools.py）；异常兜底路径返回的是中文提示句 ⇒ 解析失败即"不是结构化结果"。
    """
    if not isinstance(content, str):
        return {}
    text = content.strip()
    if not text.startswith("{"):
        return {}
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


# SSE final 里最多带多少条可回指片段（防止把整页召回结果塞进事件）。
_MAX_FINAL_EVIDENCE = 20


def build_evidence_refs(messages: list) -> list[dict]:
    """从**本轮工具结果**收集 ``cite_as`` / ``evidence_id`` / ``snippet``（T28）。

    只认机器可读的 ToolMessage（与 build_reply_meta 同源），不解析自然语言回复：
      · ``search_memories`` 返回 Recall Kernel 的 ``hits`` / ``summaries``；
      · ``get_recent_memories`` 返回 canonical ``memories``（含 evidence_id）。
    每个引用都保留原文片段，供客户端在 final 事件里回指；没有任何字段的条目
    直接跳过，避免造出"有 cite_as 却无原文"的假溯源。
    """
    refs: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for msg in _messages_since_last_human(messages):
        if getattr(msg, "type", "") != "tool":
            continue
        if str(getattr(msg, "name", "") or "") not in {"search_memories", "get_recent_memories"}:
            continue
        data = _tool_json(getattr(msg, "content", ""))
        if not data:
            continue
        groups = (data.get("hits"), data.get("summaries"), data.get("memories"), data.get("entries"))
        for group in groups:
            for item in group or []:
                if not isinstance(item, dict):
                    continue
                cite_as = str(item.get("cite_as") or "")
                evidence_id = str(item.get("evidence_id") or "")
                snippet = str(item.get("snippet") or "")
                if not any((cite_as, evidence_id, snippet)):
                    continue
                key = (cite_as, evidence_id, snippet[:80])
                if key in seen:
                    continue
                seen.add(key)
                refs.append(
                    {
                        "cite_as": cite_as,
                        "evidence_id": evidence_id,
                        "snippet": snippet,
                        "entry_id": str(item.get("entry_id") or ""),
                        "content_id": str(item.get("content_id") or ""),
                        "channel": str(item.get("channel") or ""),
                        "source_kind": str(item.get("source_kind") or ""),
                        "column": str(item.get("column") or ""),
                        "taken_at": item.get("taken_at"),
                    }
                )
                if len(refs) >= _MAX_FINAL_EVIDENCE:
                    return refs
    return refs


def _save_results(messages: list):
    for msg in _messages_since_last_human(messages):
        if getattr(msg, "type", "") != "tool" or getattr(msg, "name", "") != "save_memory":
            continue
        data = _tool_json(msg.content)
        if getattr(msg, "status", "") == "error" or (getattr(msg, "additional_kwargs", None) or {}).get("tool_failed"):
            data = {}
        yield msg, data, receipt(data)


def _apply_receipts(query: str, messages: list) -> str:
    """Only change the delivered message. Keep the original round's tool evidence."""
    outcomes = [state for _, _, state in _save_results(messages)]
    for msg in reversed(_messages_since_last_human(messages)):
        if isinstance(msg, AIMessage) and isinstance(msg.content, str) and msg.content.strip():
            text = delivered_text(query, msg.content, outcomes)
            if not text:
                # A question-only turn cannot be fixed by dropping punctuation.
                rewrite = _rewrite_reply_only(
                    query, msg.content, "只回应原话里的一个具体细节。改成一句自然的陈述，不提问，也不猜测。"
                )
                if rewrite:
                    text = delivered_text(query, rewrite, outcomes)
            msg.content = text or "我在听。"
            return msg.content
    return ""


def build_reply_meta(messages: list) -> dict:
    """从**本轮消息**里抽结构化附加（`cards` / `chips`）——不猜提示词协议、不解析自然语言。

    数据来源是 `save_memory` 的 ToolMessage（机器可读的成功结果）。为什么从**工具结果**取、
    而不是从回复文本里正则抽：
      · 文本是给 LLM 复述用的自由格式，抽取必然脆弱（模型换一句措辞就崩）；
      · 工具结果才是"到底存进去了没"的真相——文本写着"已保存"而工具其实是
        `duplicate`/失败，正是本项目最忌讳的假状态（宁可不出卡，也不出一张假卡）。
    故：`success != True` 或 `duplicate == True` 的调用**一律不产卡**。

    涉及写入的轮次只改写正文，保留原始工具消息。
    """
    round_messages = _messages_since_last_human(messages)
    args_by_call: dict[str, dict] = {}
    for msg in round_messages or []:
        if isinstance(msg, AIMessage):
            for tc in getattr(msg, "tool_calls", None) or []:
                if isinstance(tc, dict) and tc.get("name") == "save_memory":
                    call_args = tc.get("args")
                    args_by_call[str(tc.get("id") or "")] = call_args if isinstance(call_args, dict) else {}

    cards: list[dict] = []
    seen: set[str] = set()
    for msg, data, state in _save_results(messages):
        if state != "saved":
            continue
        args = args_by_call.get(str(getattr(msg, "tool_call_id", "") or "")) or {}
        content = str(args.get("content") or data.get("content") or "")
        category = str(data.get("category") or args.get("category") or "")
        mood = str(data.get("mood") or args.get("mood") or "")
        raw_topics = data.get("topics") or args.get("topics") or []
        if isinstance(raw_topics, str):
            raw_topics = [raw_topics]
        topics = [str(t) for t in raw_topics if str(t).strip()] if isinstance(raw_topics, list) else []
        title = _clip(content)
        meta_parts = [p for p in (category, mood, topics[0] if topics else "") if p]
        # 去重键用**展示字段**（不带 memory_id：id 属内部标识，不该出现在给客户端的结构化数据里）
        key = f"{title}|{' · '.join(meta_parts)}"
        if key in seen:
            continue
        seen.add(key)
        cards.append(
            {
                "title": title,
                "meta": " · ".join(meta_parts),
                "img": "",  # 文字记忆没有缩略图：留空串，客户端按空串跳过图片（不猜占位图）
                "category": category,
                "mood": mood,
                "topics": topics,
            }
        )

    chips: list[str] = []
    if cards:
        # 追问建议**由卡片本身派生**（而不是写死两句客套话）：用户刚存了「旅行」主题，
        # 最可能的下一步就是"看看这个主题还有什么"。
        first_topics = cards[0].get("topics") or []
        chips.append(f"看看「{first_topics[0]}」相关的记忆" if first_topics else "看看相关的记忆")
        chips.append("再帮我记一条")
    # T28：溯源引用随 _meta 一起进 SSE final（上游 chat_service 原样透传 _meta）。
    return {"cards": cards, "chips": chips, "evidence": build_evidence_refs(messages)}


def _resolve_max_rounds(max_rounds: int | None) -> int:
    """轮数夹紧（口径同同步版：`AGENT_MAX_ROUNDS` 默认 2，且夹到 >= 1）。"""
    if max_rounds is None:
        max_rounds = _env_int("AGENT_MAX_ROUNDS", 2)
    try:
        max_rounds = int(max_rounds)
    except (TypeError, ValueError):
        max_rounds = 2
    return max(max_rounds, 1)


def _resolve_budget_s() -> float:
    try:
        return float(os.getenv("AGENT_VALIDATOR_BUDGET_S", "20"))
    except (TypeError, ValueError):
        return 20.0


def stream_agent_with_validation(
    agent,
    query: str,
    config: dict,
    max_rounds: int | None = None,
):
    """带输出校验的**流式** Agent 运行器（生成器）。

    产出的事件（`(kind, payload)`），上游 `main.py` 逐条翻成 SSE 帧：
      · `("delta", str)`  —— 第 1 轮的 token 增量（预览用，**不是**终稿）
      · `("tool", {"phase": "started"|"done", "name": str})` —— 工具状态（供 UI 显示"在翻记忆"）
      · `("replace", str)` —— 校验重试后的**整段替换**文本（预览作废，客户端须整体覆盖）
      · `("final", {...})` —— 终稿结果（含 `_diag` 与 T28 新增的 `evidence` 引用列表，
        形状与同步版一致，可直接喂 `_normalize_reply`；`_meta.evidence` 同步透传给 SSE）

    ⚠️ 事件顺序契约：`final` **最后且仅一条**；`replace` 只可能出现在 `final` 之前。
    """
    import time

    from langchain_core.messages import HumanMessage
    from langgraph.errors import GraphRecursionError

    from yishu.observability import log_event

    max_rounds = _resolve_max_rounds(max_rounds)
    budget_s = _resolve_budget_s()
    validator = OutputValidator()
    started = time.perf_counter()
    stats: dict[str, Any] = {
        "llm_calls": 0,
        "tool_calls": 0,
        "tool_dist": {},
        "usage": {"tokens_in": 0, "tokens_out": 0, "tokens_total": 0},
    }
    rounds_used = 1

    def _accumulate_round(messages: list) -> None:
        """按**本轮**切片累加诊断（切分口径同同步版：最后一条 human 消息之后）。"""
        new_messages = _messages_since_last_human(messages)
        stats["llm_calls"] += 1
        stats["tool_calls"] += _count_tool_messages(new_messages)
        for name, n in tool_call_distribution(new_messages).items():
            stats["tool_dist"][name] = stats["tool_dist"].get(name, 0) + n
        _accumulate_usage(stats["usage"], {"messages": new_messages})

    def _finish(messages: list, status: str) -> dict:
        meta = build_reply_meta(messages)
        _apply_receipts(query, messages)
        return {
            "messages": messages,
            # T28：final 的新字段，同时挂在顶层与 _meta（上游 SSE 透传 _meta）。
            "evidence": list(meta.get("evidence") or []),
            # 结构化附加（cards/chips/evidence）：与非流式版同一实现，两端形态必须一致
            "_meta": meta,
            "_diag": {
                "rounds": rounds_used,
                "llm_calls": stats["llm_calls"],
                "tool_calls": stats["tool_calls"],
                "tool_dist": dict(stats["tool_dist"]),
                "validator_rounds": max(rounds_used - 1, 0),
                "agent_ms": int((time.perf_counter() - started) * 1000),
                "usage": dict(stats["usage"]),
                "status": status,
                "streamed": True,
                # 与非流式版同一份预算实况（token/成本/拦截原因），否则两端口径不一
                "budget": _budget_summary(),
            },
        }

    log_event("stream_round_start", round=1, max_rounds=max_rounds)
    streamed_len = 0
    hold_preview = False
    try:
        # `stream_mode` 传列表 ⇒ 逐条产出 `(mode, payload)`：
        #   messages → (message_chunk, metadata)：token 增量
        #   updates  → {node: state_update}：工具起止（messages 模式看不到 ToolMessage）
        for mode, payload in agent.stream(
            # 与同步路径同口径：图里是空的才用业务表历史播种（避免重复注入）
            {"messages": _input_messages(agent, config, query)},
            config,
            stream_mode=["messages", "updates"],
        ):
            if mode == "messages":
                chunk, _meta = payload
                if getattr(chunk, "type", "") in ("tool", "ToolMessageChunk"):
                    continue
                text = _chunk_text(chunk)
                if text:
                    streamed_len += len(text)
                    # A split receipt must never appear as a speculative success.
                    hold_preview = hold_preview or bool(PREVIEW_HOLD.search(text))
                    if not hold_preview:
                        yield ("delta", text)
                continue
            for event in _tool_events_from_update(payload):
                yield ("tool", event)
    except GraphRecursionError as exc:
        # 兜底口径同同步版：撞递归上限时对话里通常已有可用回复，取回它而不是抛 500
        log_event(
            "stream_recursion_exhausted",
            level=logging.WARNING,
            round=1,
            exc_detail=str(exc)[:120],
        )
        salvaged = _salvage_partial_reply(agent, config)
        if salvaged and salvaged[0]:
            reply_text, messages = salvaged
            log_event("stream_partial_reply_salvaged", round=1, reply_len=len(reply_text))
            _accumulate_round(messages)
            final = _finish(messages, "recursion_salvaged")
            yield ("replace", _last_ai_text(messages))
            yield ("final", final)
            return
        raise

    state = agent.get_state(config)
    messages = list((state.values or {}).get("messages") or [])
    _accumulate_round(messages)
    ai_reply = _last_ai_text(messages)
    log_event(
        "stream_round_done",
        round=1,
        reply_len=len(ai_reply),
        streamed_len=streamed_len,
        tool_calls=stats["tool_calls"],
    )
    if not ai_reply:
        log_event("stream_empty_reply", level=logging.WARNING)
        yield ("final", _finish(messages, "empty_messages"))
        return

    passed, issues = validator.validate(ai_reply, messages)
    if passed:
        log_event("validator_pass", round=1, reply_len=len(ai_reply), streamed=True)
        yield ("final", _finish(messages, "passed"))
        return

    retryable, reason = _classify_issues(issues)
    elapsed_s = time.perf_counter() - started
    budget_left = budget_s - elapsed_s
    will_retry = max_rounds > rounds_used and retryable and budget_left > _MIN_RETRY_BUDGET_S
    log_event(
        "validator_fail",
        level=logging.WARNING,
        round=1,
        issues=issues[:120],
        reply_len=len(ai_reply),
        retryable=retryable,
        reason=reason,
        budget_left_s=int(budget_left),
        will_retry=will_retry,
        streamed=True,
    )
    if not will_retry:
        if not retryable:
            status = f"terminal:{reason}"
        elif budget_left <= _MIN_RETRY_BUDGET_S:
            status = "budget_exhausted"
        else:
            status = "max_rounds"
        yield ("final", _finish(messages, status))
        return

    if any(_save_results(messages)) or "多个问句" in issues:
        # A second graph invocation can replay a write or discard its receipt.
        # Rewrite prose in isolation, exactly as for the non-streaming route.
        rewritten = _rewrite_reply_only(str(query), ai_reply, issues)
        accepted = bool(rewritten and validator.validate(rewritten, messages)[0])
        if accepted:
            messages[-1].content = rewritten
        final = _finish(messages, "empathy_rewritten" if accepted else "rounds_exhausted")
        yield ("replace", _last_ai_text(messages))
        yield ("final", final)
        return

    # ── 重试轮：无工具 agent + **非流式** ──
    # 同同步版理由：带工具重试 = 再跑一遍完整工具链（写库副作用 + 数十秒）。
    # 非流式：重试轮的文本要**整段替换**预览，本来也没有"逐字"的意义。
    try:
        from agents.agent import build_agent_no_tools

        retry_agent = build_agent_no_tools()
    except Exception as exc:  # noqa: BLE001 —— 禁止回退到可能再次写库的工具图
        log_event("no_tools_agent_unavailable", level=logging.WARNING, exc_type=type(exc).__name__)
        yield ("final", _finish(messages, "no_tools_unavailable"))
        return

    rounds_used = 2
    input_content = (
        f"{query}\n\n[校验反馈] 上一次回复存在以下问题：{issues}。请修正这些问题后重新回复用户，不要提及校验过程。"
    )
    log_event("stream_retry_round_start", round=2, has_feedback=True)
    result2 = retry_agent.invoke({"messages": [HumanMessage(content=input_content)]}, config)
    messages2 = list(result2.get("messages") or [])
    _accumulate_round(messages2)
    text2 = _last_ai_text(messages2)
    passed2, issues2 = validator.validate(text2, messages2)
    log_event(
        "stream_retry_round_done",
        round=2,
        reply_len=len(text2),
        passed=passed2,
        issues=issues2[:120],
    )
    final = _finish(messages2, "passed" if passed2 else "rounds_exhausted")
    if text2:
        yield ("replace", _last_ai_text(messages2))
    yield ("final", final)
