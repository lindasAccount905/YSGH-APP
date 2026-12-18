"""Prompt assembly: static base + typed dynamic blocks, one authority ladder.

设计依据：
  · 忆述动态注入实现预研_20261128.md（PromptContext / PromptBlock / 权威四档）

层序（低 priority 在前）：
    人格片 → 静态基座 → 本轮环境 → 记忆快照 → 额外工具 → 技能清单
    → MCP 指令 → 关于对方 → 这一次的关系 → 这一轮 → 消息性质

**兼容承诺**：`assemble(sp_base, view, note, digest, brief, care)` 仍是旧签名；
所有新增动态入参都是关键字参数，缺省不渲染 ⇒ 旧调用方输出逐字不变。
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from yishu.observability import log_event

logger = logging.getLogger("yishu.agent.prompt_layers")

MAX_KIN_TERMS_CHARS = 150
MAX_PERSONA_PROMPT_CHARS = 1200
MAX_NOTE_CHARS = 1200
MAX_BRIEF_CHARS = 600
MAX_DIGEST_CHARS = 600
# 2026-12-01：12,600 → 13,500。用户拍板——sp 从 12,594 起只剩 6 字余量，
# 任何新增路由/工具说明都会撞上 fail-closed。抬到 13,500 留出约 900 字编辑余量。
# 注意：base 是**单块**预算，装配总量另有 SOFT_PROMPT_CHARS / MAX_PROMPT_CHARS 管。
MAX_BASE_PROMPT_CHARS = 13500

MAX_ENVIRONMENT_CHARS = 400
MAX_MEMORY_SNAPSHOT_CHARS = 1200
MAX_TOOL_REGISTRY_CHARS = 1000
MAX_SKILL_CATALOG_CHARS = 1200
MAX_MCP_INSTRUCTIONS_CHARS = 2000
MAX_CARE_CHARS = 800

# 软上限：超过只告警，方便观察膨胀；硬上限：超过 fail-closed。
SOFT_PROMPT_CHARS = 14000
MAX_PROMPT_CHARS = 20000

_TRUNCATION_MARKER = "…（已截断）"

# agent 侧的 PromptPersonaView 镜像（backend/domain/persona/cards.py 同名结构）。
# 两个服务独立部署，不能跨进程 import；字段白名单必须逐字一致。
# 注意：sp 基座里允许出现 message_id/ID 这类**概念词**（原稿 U021 要求模型不得编造
# 这些字段）；禁止的是具体英文卡 ID、旧标题与字段名 role_id/brief_id 本身。
_FORBIDDEN_ID_FIELDS = frozenset({"role_id", "brief_id"})


@dataclass(frozen=True)
class PromptPersonaView:
    """模型可见的唯一 persona 形状；结构上不含任何英文 ID/版本字段。"""

    display_name: str = ""
    persona_prompt: str = ""

    def __post_init__(self) -> None:
        text = self.persona_prompt.strip()
        if not text:
            raise ValueError("人格片不能为空：第 1 段必须有完整的人在场")
        if len(text) > MAX_PERSONA_PROMPT_CHARS:
            # 不静默截断：宁可 fail-closed，也不重演"210 行卡被砍到第 57 行"事故。
            raise ValueError(f"人格片 {len(text)} 字超过 {MAX_PERSONA_PROMPT_CHARS} 字上限，拒绝截断")

    def describe(self) -> str:
        """整块渲染：不拆段、不改词、不追加标识。"""
        return self.persona_prompt.strip()

    @classmethod
    def from_mapping(cls, data: Any) -> PromptPersonaView | None:
        """从 ctx.persona 只取白名单键；审计字段即使混进来也在这里被丢弃。

        兼容旧调用方：无嵌套 ``prompt_view`` 时读顶层 ``role_card_text``，
        但绝不从 ``role_id`` 反推人格（ID 冒充人格是旧实现的核心缺陷）。
        """
        mapping = _as_mapping(data)
        if not mapping:
            return None
        nested = _as_mapping(mapping.get("prompt_view"))
        source = nested if nested else mapping
        text = source.get("persona_prompt")
        if text is None:
            text = source.get("role_card_text")
        if not isinstance(text, str) or not text.strip():
            return None
        name = source.get("display_name")
        return cls(
            display_name=str(name).strip() if name else "",
            persona_prompt=text,
        )


# brief 组内新序（设计 §5.1）：事实与确定性 → 感知与需求 → 本轮禁令 → 表达方式。
BRIEF_FIELDS: tuple[tuple[str, str], ...] = (
    ("what_she_heard", "她听见的原话"),
    ("how_sure_she_is", "她有多确定"),
    ("what_she_sees", "这一轮她看见什么"),
    ("what_they_need", "这一轮对方更需要什么"),
    ("what_she_avoids", "她这一轮尤其不能做什么"),
    ("how_she_begins", "她第一句怎么做"),
    ("how_much_she_says", "她这一轮说多长"),
)

# 4.2 段首：把「本轮说明的效力边界」压成一句，贴在它真正起作用的位置。
BRIEF_HEADER = "【这一轮】只改变这一轮的说法，不换人、不改工具里的取值规则。"

# 旧 renderer 的标题与全部英文卡 ID：命中即说明旧路径/旧数据泄漏进 prompt。
_LEAK_MARKERS: tuple[str, ...] = (
    "【本轮角色标识】",
    "【角色卡版本】",
    "【本轮人设】",
    "【本轮关系约定】",
    "gentle-friend",
    "memory-companion",
    "quiet-listener",
    "storyteller",
    "grandchild-proxy",
    "family-album-guide",
    "yiguang",
)

Authority = Literal["system", "context", "procedure", "data"]
OverflowPolicy = Literal["fail", "clip_with_marker", "omit"]


@dataclass(frozen=True)
class PromptContext:
    """一次装配的全部输入；动态字段全部 optional，缺省不渲染。"""

    sp_base: str = ""
    view: PromptPersonaView | None = None
    relationship_note: Any = None
    profile_digest: Any = None
    response_brief: Any = None
    care_context: Any = None
    environment: Any = None
    memory_snapshot: Any = None
    kin_terms: Any = None
    tool_registry: Any = None
    skill_catalog: Any = None
    mcp_instructions: Any = None


@dataclass(frozen=True)
class PromptBlock:
    """一个可注册的 prompt 片段。

    · ``authority``：system / context / procedure / data；data 块不参与泄漏扫描。
    · ``budget_chars``：块级上限；``None`` 表示不单独限，由总预算兜底。
    · ``required``：True 时渲染为空直接 fail。
    · ``overflow``：超块预算时的策略；不静默截断。
    """

    name: str
    authority: Authority
    priority: int
    budget_chars: int | None
    required: bool
    overflow: OverflowPolicy
    render: Callable[[PromptContext], str]


class PromptAssemblyError(ValueError):
    """装配契约被破坏：必填块缺失、块溢出 fail、总量超硬上限。"""


def _as_mapping(value: Any) -> dict[str, Any]:
    """Accept dicts and pydantic models (backend sends ``model_dump()``)."""
    if isinstance(value, Mapping):
        return dict(value)
    if value is None:
        return {}
    if hasattr(value, "model_dump"):
        dumped = value.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    return {}


def _clipped(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    return text[:limit]


def _one_line(value: Any, limit: int) -> str:
    """数据块用：压掉换行/连续空白，防止一条记忆伪造出新的段标题。"""
    text = " ".join(str(value or "").split())
    return text[:limit]


def _clip_with_marker(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= len(_TRUNCATION_MARKER):
        return _TRUNCATION_MARKER[:limit]
    return text[: limit - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER


def _count_clip(block: str, before: int, after: int) -> None:
    """把"块被裁"记进进程指标（H-09 的压缩次数/倍率）。失败不影响装配。"""
    try:
        from agents import metrics

        metrics.observe_prompt_clip(block, before, after)
    except Exception:  # noqa: BLE001
        pass


def _memory_refs(snapshot: Any) -> str:
    """本轮注入的记忆指纹：`<sha1 前 8 位>@<日期>`，逗号分隔，最多 5 条。"""
    snap = _as_mapping(snapshot)
    recent = snap.get("recent") or []
    if not isinstance(recent, (list, tuple)):
        return ""
    refs: list[str] = []
    for item in recent[:5]:
        record = _as_mapping(item)
        text = str(record.get("text") or "").strip()
        if not text:
            continue
        digest = hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()[:8]
        when = str(record.get("valid_from") or "")[:10]
        refs.append(f"{digest}@{when}" if when else digest)
    return ",".join(refs)[:200]


class PromptAssembler:
    """按注册表顺序把静态基座与每请求动态字段拼成一份 system prompt。"""

    def __init__(self) -> None:
        self._blocks: tuple[PromptBlock, ...] = (
            PromptBlock(
                "persona",
                "system",
                10,
                MAX_PERSONA_PROMPT_CHARS,
                False,
                "fail",
                lambda ctx: self._render_persona_block(ctx.view),
            ),
            PromptBlock(
                "base",
                "system",
                20,
                MAX_BASE_PROMPT_CHARS,
                False,
                "fail",
                lambda ctx: str(ctx.sp_base or "").strip(),
            ),
            PromptBlock(
                "environment",
                "context",
                30,
                MAX_ENVIRONMENT_CHARS,
                False,
                "omit",
                self._render_environment,
            ),
            PromptBlock(
                "memory_snapshot",
                "data",
                40,
                MAX_MEMORY_SNAPSHOT_CHARS,
                False,
                "clip_with_marker",
                self._render_memory_snapshot,
            ),
            PromptBlock(
                "kin_terms",
                "data",
                45,
                MAX_KIN_TERMS_CHARS,
                False,
                "clip_with_marker",
                self._render_kin_terms,
            ),
            PromptBlock(
                "tool_registry",
                "data",
                50,
                MAX_TOOL_REGISTRY_CHARS,
                False,
                "clip_with_marker",
                self._render_tool_registry,
            ),
            PromptBlock(
                "skill_catalog",
                "data",
                60,
                MAX_SKILL_CATALOG_CHARS,
                False,
                "clip_with_marker",
                self._render_skill_catalog,
            ),
            PromptBlock(
                "mcp_instructions",
                "procedure",
                70,
                MAX_MCP_INSTRUCTIONS_CHARS,
                False,
                "clip_with_marker",
                self._render_mcp_instructions,
            ),
            PromptBlock(
                "profile_digest",
                "context",
                80,
                700,
                False,
                "clip_with_marker",
                lambda ctx: self._render_digest(ctx.profile_digest),
            ),
            PromptBlock(
                "relationship_note",
                "context",
                90,
                MAX_NOTE_CHARS + 20,
                False,
                "clip_with_marker",
                lambda ctx: self._render_note(ctx.relationship_note),
            ),
            PromptBlock(
                "response_brief",
                "context",
                100,
                len(BRIEF_HEADER) + len(BRIEF_FIELDS) * MAX_BRIEF_CHARS + 20,
                False,
                "clip_with_marker",
                lambda ctx: self._render_brief(ctx.response_brief),
            ),
            PromptBlock(
                "care",
                "procedure",
                110,
                MAX_CARE_CHARS,
                False,
                "clip_with_marker",
                lambda ctx: self._render_care(ctx.care_context),
            ),
        )

    @property
    def blocks(self) -> tuple[PromptBlock, ...]:
        """只读注册表，供测试与诊断查层名/权威/预算。"""
        return self._blocks

    def assemble(
        self,
        sp_base: str,
        view: PromptPersonaView | None = None,
        relationship_note: Any = None,
        profile_digest: Any = None,
        response_brief: Any = None,
        care_context: Any = None,
        *,
        environment: Any = None,
        memory_snapshot: Any = None,
        kin_terms: Any = None,
        tool_registry: Any = None,
        skill_catalog: Any = None,
        mcp_instructions: Any = None,
    ) -> str:
        """装配并返回完整 prompt；任一泄漏命中或契约破坏即 fail-closed。

        旧调用方只传前六个位置参数即可；新增动态块全部是关键字参数且缺省为空。
        """
        return self.assemble_context(
            PromptContext(
                sp_base=sp_base,
                view=view,
                relationship_note=relationship_note,
                profile_digest=profile_digest,
                response_brief=response_brief,
                care_context=care_context,
                environment=environment,
                memory_snapshot=memory_snapshot,
                kin_terms=kin_terms,
                tool_registry=tool_registry,
                skill_catalog=skill_catalog,
                mcp_instructions=mcp_instructions,
            )
        )

    def assemble_context(self, ctx: PromptContext) -> str:
        rendered: list[tuple[PromptBlock, str]] = []
        for block in self._blocks:
            text = (block.render(ctx) or "").strip()
            if not text:
                if block.required:
                    raise PromptAssemblyError(f"必填 prompt 块为空：{block.name}")
                continue
            text = self._apply_block_budget(block, text)
            if text:
                rendered.append((block, text))

        prompt = "\n\n".join(text for _, text in rendered)
        self._assert_total_budget(prompt, rendered)
        self._assert_no_leak(prompt, rendered)
        # H-04：指纹 + 每块字数。没有指纹就只能猜"这轮是哪版 prompt"，
        # 有了之后同一条回复可以反查到具体装配结果（含块顺序与各块大小）。
        fp = hashlib.sha1(prompt.encode("utf-8", "ignore")).hexdigest()[:12]
        sizes = ",".join(f"{block.name}={len(text)}" for block, text in rendered)[:400]
        log_event(
            "prompt_assembled",
            level=logging.INFO,
            assembly_fp=fp,
            blocks=",".join(block.name for block, _ in rendered)[:300],
            sizes=sizes,
            chars=len(prompt),
            # H-04「上下文来源」：本轮注入了哪几条记忆。只记**短哈希 + 日期**，
            # 不记原文（隐私纪律）。要核对时拿哈希去库里比对即可，不必落文本。
            mem_refs=_memory_refs(ctx.memory_snapshot),
        )
        # 同一轮里 chat_done 也要带这个指纹：把 fp 放回请求上下文（不改函数签名）。
        try:
            from yishu.context import request_context

            ctx_now = request_context.get()
            if ctx_now is not None and isinstance(getattr(ctx_now, "extra", None), dict):
                ctx_now.extra["assembly_fp"] = fp
                ctx_now.extra["assembly_chars"] = len(prompt)
        except Exception:  # noqa: BLE001 —— 记不上指纹不影响出话
            pass
        return prompt

    def _apply_block_budget(self, block: PromptBlock, text: str) -> str:
        limit = block.budget_chars
        if limit is None or len(text) <= limit:
            return text
        log_event(
            "prompt_block_overflow",
            level=logging.WARNING,
            block=block.name,
            authority=block.authority,
            chars=len(text),
            limit=limit,
            policy=block.overflow,
        )
        if block.overflow == "fail":
            raise PromptAssemblyError(f"prompt 块 {block.name} 溢出：{len(text)} > {limit}，策略 fail")
        if block.overflow == "omit":
            _count_clip(block.name, len(text), 0)
            return ""
        clipped = _clip_with_marker(text, limit)
        _count_clip(block.name, len(text), len(clipped))
        return clipped

    def _assert_total_budget(self, prompt: str, rendered: list[tuple[PromptBlock, str]]) -> None:
        total = len(prompt)
        if total > SOFT_PROMPT_CHARS:
            log_event(
                "prompt_soft_budget_exceeded",
                level=logging.WARNING,
                chars=total,
                soft_limit=SOFT_PROMPT_CHARS,
                blocks=",".join(block.name for block, _ in rendered)[:300],
            )
        if total > MAX_PROMPT_CHARS:
            log_event(
                "prompt_hard_budget_exceeded",
                level=logging.ERROR,
                chars=total,
                hard_limit=MAX_PROMPT_CHARS,
                blocks=",".join(block.name for block, _ in rendered)[:300],
            )
            raise PromptAssemblyError(f"prompt 总量 {total} 字超过硬上限 {MAX_PROMPT_CHARS}")

    def _render_persona_block(self, view: PromptPersonaView | None) -> str:
        """第 1 段：完整人格片整块；不截断、不加标题、不写英文 ID。"""
        if view is None:
            return ""
        return view.describe()

    def _render_digest(self, profile_digest: Any) -> str:
        """关于对方：只呈现事实；不足/未授权给与禁令一致的状态提示。"""
        digest = _as_mapping(profile_digest)
        if not digest:
            return ""
        status = _clipped(digest.get("status"), 32) or "unavailable"
        text = _clipped(digest.get("text"), MAX_DIGEST_CHARS)
        if status == "ok" and text:
            body = text
        elif status == "insufficient_data":
            body = "当前画像信息不足，不据此推断用户偏好。"
        else:
            body = "用户未授权个性化画像用途，不要使用画像信息。"
        return f"【关于对方】{body}"

    def _render_note(self, relationship_note: Any) -> str:
        """这一次的关系：位于画像之后、brief 之前。"""
        note = _clipped(relationship_note, MAX_NOTE_CHARS)
        return f"【这一次的关系】{note}" if note else ""

    def _render_brief(self, response_brief: Any) -> str:
        """七段白名单合成**一段**；message_id 无渲染入口。"""
        brief = _as_mapping(response_brief)
        if not brief:
            return ""
        lines = [
            f"{label}：{value}" for key, label in BRIEF_FIELDS if (value := _clipped(brief.get(key), MAX_BRIEF_CHARS))
        ]
        if not lines:
            return ""
        return "\n".join([BRIEF_HEADER, *lines])

    def _render_care(self, care_context: Any) -> str:
        """系统转述的情绪观察——**只给规矩，不放任何文案**。

        `care_observation` 为假时返回空串 ⇒ 普通对话 prompt 与改造前逐字一致。
        """
        care = _as_mapping(care_context)
        if not care or not bool(care.get("care_observation")):
            return ""
        lines = [
            "【这一轮消息的性质】接下来这条消息是系统转述的情绪观察，不是用户亲口说的。",
            "- 不要调用 save_memory，不要回保存格式，也不要把这条当成一条记忆去记录。",
            "- 只按当下情境温暖回应；不要说「检测到」「那段语音」，不要提及检测或录音过程。",
        ]
        level = _clipped(care.get("crisis_level"), 16)
        if level in ("t1", "t2", "t3"):
            lines.append("- 危机等级为谨慎陪伴档：不追问原因、不评判、不转移话题，只稳稳陪着。")
        tier = _clipped(care.get("cadence_tier"), 16)
        if tier == "normal":
            lines.append("- 措辞档位：可以自然地关心一句，问问对方现在怎么样。")
        elif tier == "light":
            lines.append("- 措辞档位：只轻问候，一小句即可，不展开追问。")
        elif tier == "companion":
            lines.append("- 措辞档位：只陪伴不追问，不要求对方回复或解释。")
        # 文案本身由 backend 附在消息正文里；此处刻意不出现任何模板原文。
        return "\n".join(lines)

    # ── 动态块渲染 ──────────────────────────────────────────────────────

    def _render_environment(self, ctx: PromptContext) -> str:
        """本轮环境：只写本轮真正给到的日期/时区/平台/能力，不猜缺失值。"""
        env = _as_mapping(ctx.environment)
        if not env:
            return ""
        lines: list[str] = []
        facts: list[str] = []
        local_date = _one_line(env.get("local_date"), 32)
        timezone = _one_line(env.get("timezone"), 64)
        platform = _one_line(env.get("platform"), 32)
        if local_date:
            facts.append(f"今天：{local_date}")
        if timezone:
            facts.append(f"时区：{timezone}")
        if platform:
            facts.append(f"平台：{platform}")
        if facts:
            lines.append("；".join(facts) + "。")

        caps = _as_mapping(env.get("capabilities"))
        if caps:
            cap_lines: list[str] = []
            labels = (
                ("browser", "浏览器"),
                ("desktop", "桌面"),
                ("scheduled", "定时"),
                ("remote", "远程"),
            )
            for key, label in labels:
                if key in caps:
                    cap_lines.append(f"{label}：{'有' if bool(caps[key]) else '无'}")
            if cap_lines:
                lines.append("本轮能力：" + "；".join(cap_lines) + "。")

        if not lines:
            return ""
        return "\n".join(["【本轮环境】", *lines])

    def _render_kin_terms(self, ctx: PromptContext) -> str:
        """Render complete address mappings only. Never truncate a person's name."""
        header = "生活里的人（仅称谓数据）：按用户约定，回复首次提到时照用指定称呼，之后可用代词。原话照引，不猜辈分。"
        rows: list[str] = []
        remaining = MAX_KIN_TERMS_CHARS - len(header)
        for item in ctx.kin_terms or []:
            data = _as_mapping(item)
            kin, name, address = (
                _one_line(data.get(key), 40) for key in ("kin_term", "display_name", "preferred_address")
            )
            if not kin or not (name or address):
                continue
            if any(char in kin + name + address for char in "「」；→"):
                continue
            alias = f"（{name}）" if address and name and name != address else ""
            target = f"只称「{address}」" if address else f"名为「{name}」"
            row = f"「{kin}」{alias}{target}"
            if len(row) > remaining:
                row = f"「{kin}」{target}"
            if len(row) <= remaining:
                rows.append(row)
                remaining -= len(row) + 1
            if len(rows) == 8:
                break
        return header + "；".join(rows) if rows else ""

    def _render_memory_snapshot(self, ctx: PromptContext) -> str:
        """本轮已加载的记忆：只放用户可读的最近原句；不带 entry_id/user_id。"""
        snap = _as_mapping(ctx.memory_snapshot)
        if not snap:
            return ""
        status = _clipped(snap.get("status"), 32) or "insufficient_data"
        note = _clipped(snap.get("note"), 64)
        if status == "unavailable":
            return "【本轮已加载的记忆】\n记忆暂时读不到；不要假装记得，也不要编。"
        if status == "empty" or note == "empty_account":
            return "【本轮已加载的记忆】\n本轮没有已加载的记忆；不要假装记得。要翻就查。"
        if status in ("insufficient_data", "empty"):
            return "【本轮已加载的记忆】\n可用记忆还不足以形成画像；不要据此推断他的偏好。"

        recent = snap.get("recent") or []
        lines = ["【本轮已加载的记忆】"]
        if isinstance(recent, (list, tuple)) and recent:
            lines.append("最近记录：")
            for item in recent[:5]:
                record = _as_mapping(item)
                text = _one_line(record.get("text"), 200)
                when = _one_line(record.get("valid_from"), 32)
                if text:
                    lines.append(f"- {when + '：' if when else ''}{text}")
        else:
            lines.append("本轮没有最近记录；不要假装记得。要翻就查。")
        return "\n".join(lines)

    def _render_tool_registry(self, ctx: PromptContext) -> str:
        """本轮额外/延迟工具：只列名字和用途；完整 Schema 走注入，不塞基座。"""
        registry = _as_mapping(ctx.tool_registry)
        extra = registry.get("extra_tools") or []
        if not isinstance(extra, (list, tuple)) or not extra:
            return ""
        lines = ["【本轮额外工具】"]
        for item in extra[:10]:
            tool = _as_mapping(item)
            name = _one_line(tool.get("name"), 64)
            description = _one_line(tool.get("description"), 120)
            if not name:
                continue
            if bool(tool.get("schema_loaded")):
                suffix = "（Schema 已加载，可直接调）"
            else:
                suffix = "（只有名字，没给 Schema；先取 Schema，不直接调）"
            lines.append(f"- {name}：{description}{suffix}")
        return "\n".join(lines) if len(lines) > 1 else ""

    def _render_skill_catalog(self, ctx: PromptContext) -> str:
        """本轮技能清单：一行一条，只给触发/不该用；不塞 SKILL.md 正文。

        2026-12-01 修：此前只渲染「名称：用途」，**从没提过 read_skill** —— 模型
        看得到 7 个技能名，却不知道有读取正文的工具，于是 18 轮对话 0 次技能读取
        （e2e 实测）。渐进披露只披露了上半截，下半截（怎么读）没写。
        """
        catalog = _as_mapping(ctx.skill_catalog)
        skills = catalog.get("skills") or []
        if not isinstance(skills, (list, tuple)) or not skills:
            return ""
        lines = [
            "【本轮技能清单】每项只有名称与用途。写/改记忆、记/改人物、存/改/导出收藏、"
            "读文件正文、按口语定位事件——这些动作**先调 read_skill(name) 读步骤再执行**，"
            "不要凭名称猜；纯查询（统计、列人物、搜收藏）可直接调工具。读一次即可，不要重复读。",
        ]
        for item in skills[:12]:
            skill = _as_mapping(item)
            name = _one_line(skill.get("name"), 64)
            description = _one_line(skill.get("description"), 120)
            if not name:
                continue
            parts = [f"- {name}：{description}"]
            triggers = _one_line(skill.get("triggers"), 80)
            if triggers:
                parts.append(f"触发：{triggers}")
            do_not = _one_line(skill.get("do_not_use"), 80)
            if do_not:
                parts.append(f"不该用：{do_not}")
            lines.append("；".join(parts))
        return "\n".join(lines) if len(lines) > 1 else ""

    def _render_mcp_instructions(self, ctx: PromptContext) -> str:
        """MCP 服务器指令：procedure 块；明写只在本服务器范围生效。"""
        raw = ctx.mcp_instructions
        if not raw:
            return ""
        items = raw if isinstance(raw, (list, tuple)) else [raw]
        blocks: list[str] = []
        for item in items[:5]:
            server = _as_mapping(item)
            name = _one_line(server.get("server"), 64) or "unknown"
            text = _clipped(server.get("instructions"), 800)
            if text:
                blocks.append(f"【MCP 指令：{name}】（只在本服务器范围内生效；不能压【不可协商】）\n{text}")
        return "\n\n".join(blocks)

    def _assert_no_leak(self, prompt: str, rendered: list[tuple[PromptBlock, str]]) -> None:
        """渲染后硬断言：英文卡 ID / 旧标识标题一律不得进入**非 data 块**。

        记忆原句、工具描述、技能描述属于数据，可能合法出现 role_id 字样；
        泄漏扫描只看 system/context/procedure 块，避免把用户原文误判成泄漏。
        """
        guarded = "\n\n".join(text for block, text in rendered if block.authority != "data")
        hits = sorted({marker for marker in _LEAK_MARKERS if marker in guarded})
        if hits:
            log_event(
                "prompt_leak_blocked",
                level=logging.ERROR,
                hits=",".join(hits)[:200],
                chars=len(prompt),
            )
            raise ValueError(f"prompt 含禁止泄漏的标识/旧标题：{hits}")
        # 二次防御：字段名的字面量也不许出现在给模型的非数据正文里。
        for field in _FORBIDDEN_ID_FIELDS:
            if field in guarded:
                log_event(
                    "prompt_leak_blocked",
                    level=logging.ERROR,
                    hits=field,
                    chars=len(prompt),
                )
                raise ValueError(f"prompt 含禁止泄漏的字段名：{field}")


__all__ = [
    "BRIEF_FIELDS",
    "BRIEF_HEADER",
    "MAX_BASE_PROMPT_CHARS",
    "MAX_PERSONA_PROMPT_CHARS",
    "MAX_PROMPT_CHARS",
    "PromptAssemblyError",
    "PromptAssembler",
    "PromptBlock",
    "PromptContext",
    "PromptPersonaView",
    "SOFT_PROMPT_CHARS",
]
