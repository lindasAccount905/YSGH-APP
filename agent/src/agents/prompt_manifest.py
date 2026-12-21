"""prompt 身份指纹（任务书 02 · P-06）。

## 要回答的唯一问题：**这一轮到底是哪一版 prompt？**

改造前日志里只有 `assembly_fp`（一次装配结果整体的哈希）。它能回答
"这两轮的装配结果是否相同"，但答不出"**变的是哪一块**"：

    · 改了基座 sp            → assembly_fp 变
    · 改了角色卡文案         → assembly_fp 变
    · 改了一个技能说明       → assembly_fp 变
    · 改了某个工具的 docstring（工具描述会进模型 schema，等价于 prompt 的一部分）
                             → assembly_fp **不变**（它只哈希 system prompt 文本）

上面四种在日志上是同一个信号，只能靠翻 git 历史去猜。本模块把 prompt 的四个
可变来源**分别**指纹化，再合成一个 `manifest_fp`：

    sp      —— 基座 system prompt：设了 AGENT_PROMPT_FILE 就用文件内容，否则用
               `config/agent_llm_config.json` 的 `sp`（与 `_prompt_state()` 同一真源）
    cards   —— 角色卡文案载体 `backend/app/domain/persona/service.py` 的文件字节
    skills  —— 技能目录 `agent/src/skills/**/*.md`（按路径排序后拼接）
    tools   —— `agents.agent._TOOL_LIST()` 的工具名 + 描述（按名称排序后拼接）

## ⚠️ 字段名纪律：**不得含 "prompt"**

`yishu.observability._reject_sensitive` 用**子串匹配 + 抛异常**（不是静默丢弃）
拦截敏感字段名。字段名里带一个 `prompt` 子串，`log_event` 就抛
`SensitiveFieldError`；上层 `except` 一吞，整条埋点**静默失效**（这个坑真踩过）。
因此对外一律用：

    sp_fp / cards_fp / skills_fp / tools_fp / manifest_fp

## ⚠️ 缓存

`/health` 与每一轮 `chat_done` 都会读这些指纹，不能每次都重扫 7 个技能文件 +
27KB 的角色卡源码。缓存按**相关文件 mtime** 失效：配置 JSON 的 mtime、
`AGENT_PROMPT_FILE(_B)` 的 mtime、角色卡与技能文件的 mtime 任一变化即重算。

工具描述的变化**不会**让缓存失效——这是刻意的：`_TOOL_LIST()` 在模块 import 时
就固化了工具对象，改工具代码本来就必须重启进程，重启即空缓存。若为此每轮重算
18 个工具描述，等于用真实成本换一个不会发生的场景。
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

#: `agent/` 目录（本文件是 `agent/src/agents/prompt_manifest.py`）
AGENT_ROOT = Path(__file__).resolve().parents[2]
#: 仓库根（要读 `backend/` 下的角色卡）
REPO_ROOT = AGENT_ROOT.parent
#: sp 的唯一真源（与 `agents.agent.LLM_CONFIG` 指向同一个文件）
LLM_CONFIG = AGENT_ROOT / "config" / "agent_llm_config.json"
#: 角色卡文案载体（服务端渲染 role card 的模块）
PERSONA_SERVICE = REPO_ROOT / "backend" / "app" / "domain" / "persona" / "service.py"
#: 技能目录（与 `agents.skills.SKILLS_DIR` 指向同一个目录）
SKILLS_DIR = AGENT_ROOT / "src" / "skills"

#: 短指纹长度。与 `prompt_layers.assembly_fp` / `agent_built.sp_fp` 的 12 位保持一致，
#: 便于在同一条日志里横向比对长度。
FP_CHARS = 12

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"key": None, "value": None}


# ── 基础工具 ────────────────────────────────────────────────────────────────


def _sha1_text(text: str) -> str:
    """文本按其 UTF-8 字节求 sha1（不做任何归一化）。

    ⚠️ sha1 在这里**不是安全用途**：它只做「内容是否变化」的短指纹（12 位前缀入
    日志），与运行期已有的 `assembly_fp` / `agent_built.sp_fp` 同一口径。换成 sha256
    反而会让三处指纹长度对不齐，日志里无法横向比对。
    """
    return hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()  # noqa: S324 —— 指纹非安全用途


def _sha1_bytes(data: bytes) -> str:
    """原始字节求 sha1（同上：仅作变更指纹）。"""
    return hashlib.sha1(data).hexdigest()  # noqa: S324 —— 指纹非安全用途


def _mtime(path: Path) -> float:
    """取 mtime；文件不存在返回 0.0（不抛异常——指纹不该因缺文件而崩）。"""
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _model_name() -> str:
    """当前生效的模型名（取唯一出口的 active profile，与运行期一致）。"""
    try:
        from lingqu_chat_model import active_model_info

        return str(active_model_info().get("model") or "")
    except Exception:  # noqa: BLE001 —— 取不到就空串，指纹仍可用
        return ""


def _read_config_sp() -> str:
    """读 8 块拼装后的 sp；文件不可用时回落到 JSON。"""
    try:
        from agents.sp_loader import load_sp

        text = load_sp()
        if text.strip():
            return text
    except (OSError, ValueError):
        pass
    try:
        with open(LLM_CONFIG, encoding="utf-8") as f:
            return str(json.load(f).get("sp") or "")
    except (OSError, ValueError):
        return ""


def _skill_files() -> list[Path]:
    """技能目录下所有 Markdown，按路径排序（顺序稳定 ⇒ 指纹稳定）。"""
    if not SKILLS_DIR.is_dir():
        return []
    try:
        return sorted(SKILLS_DIR.rglob("*.md"), key=lambda p: p.as_posix())
    except OSError:
        return []


def _watched_paths() -> list[Path]:
    """参与缓存失效判定的文件（不含可变的环境变量解析结果）。"""
    return [LLM_CONFIG, PERSONA_SERVICE, *_skill_files()]


def _tools_digest_source() -> str:
    """工具名 + 描述，按名称排序后拼成待哈希文本。"""
    try:
        from agents.agent import _TOOL_LIST  # 延迟导入：agent.py 顶层 import 本模块

        tools = _TOOL_LIST()
    except Exception:  # noqa: BLE001 —— 工具清单取不到就给空集指纹，不阻断对话
        return ""
    pairs: list[tuple[str, str]] = []
    for tool in tools:
        pairs.append(
            (
                str(getattr(tool, "name", "") or ""),
                str(getattr(tool, "description", "") or ""),
            )
        )
    pairs.sort(key=lambda item: item[0])
    return "\n".join(f"{name}\n{desc}" for name, desc in pairs)


def _skills_digest_source() -> str:
    """所有技能 md（带相对路径前缀）按路径排序后拼接。"""
    parts: list[str] = []
    for path in _skill_files():
        try:
            rel = path.relative_to(AGENT_ROOT).as_posix()
        except ValueError:
            rel = path.as_posix()
        try:
            body = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            body = ""
        # 带路径：技能**改名/搬家**也算 prompt 变化（只哈希正文会看不见）
        parts.append(f"{rel}\n{body}")
    return "\n".join(parts)


def reset_manifest_cache() -> None:
    """清空指纹缓存（测试与"改了环境变量后主动刷新"用）。"""
    with _CACHE_LOCK:
        _CACHE["key"] = None
        _CACHE["value"] = None


# ── 主入口 ──────────────────────────────────────────────────────────────────


def compute_manifest(variant: str = "B") -> dict:
    """当前生效 prompt 各来源的指纹清单。

    Args:
        variant: 灰度分组（`A` / `B`）。B 组可能由 `AGENT_PROMPT_FILE_B` 单独指一份
            sp，因此 sp 指纹必须按分组算——这与 `_prompt_state(variant)` 的口径一致。

    Returns:
        dict，字段：
            sp_sha1     基座 sp 全文的 sha1（未归一化；"改一个空格也算变"）
            sp_chars    基座 sp 字数（与 sp_budget 的预算口径一致）
            cards_sha1  角色卡载体文件字节的 sha1；文件不存在为 None
            skills_sha1 全部技能 md 的拼接 sha1
            tools_sha1  工具名 + 描述的拼接 sha1
            model       当前生效模型名
            manifest_fp 上述字段规范化 JSON 的 sha1 前 12 位
    """
    # 与运行期同源：`_prompt_state()` 已处理 AGENT_PROMPT_FILE / _B / 回落 config。
    sp_text = ""
    sp_key: tuple[float, float | str] = (0.0, 0.0)
    try:
        from agents.agent import _prompt_state

        sp_text, sp_key, _source = _prompt_state(variant)
    except Exception:  # noqa: BLE001 —— 兜底：配置直读，保证指纹可用
        sp_text = _read_config_sp()

    model = _model_name()
    paths = _watched_paths()
    cache_key = (
        variant,
        tuple(sp_key),
        model,
        tuple((p.as_posix(), _mtime(p)) for p in paths),
    )

    with _CACHE_LOCK:
        if _CACHE["key"] == cache_key and _CACHE["value"] is not None:
            return dict(_CACHE["value"])

    cards_sha1: str | None = None
    try:
        if PERSONA_SERVICE.is_file():
            cards_sha1 = _sha1_bytes(PERSONA_SERVICE.read_bytes())
    except OSError:
        cards_sha1 = None

    body: dict[str, Any] = {
        "sp_sha1": _sha1_text(sp_text),
        "sp_chars": len(sp_text),
        "cards_sha1": cards_sha1,
        "skills_sha1": _sha1_text(_skills_digest_source()),
        "tools_sha1": _sha1_text(_tools_digest_source()),
        "model": model,
    }
    # 规范化 JSON（键排序 + 紧凑分隔符）⇒ 同一份输入永远同一串字节 ⇒ 同一 fp。
    body["manifest_fp"] = _sha1_text(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")))[
        :FP_CHARS
    ]

    with _CACHE_LOCK:
        _CACHE["key"] = cache_key
        _CACHE["value"] = dict(body)
    return dict(body)


def prompt_fingerprints(variant: str = "B") -> dict[str, str]:
    """摊平成可直接入日志 / 入 `/health` 的短指纹字典。

    字段名刻意**不含 "prompt"**（observability 敏感词门禁会抛异常）。
    `cards_sha1` 为 None（角色卡文件不存在）时对应字段给空串。
    """
    manifest = compute_manifest(variant)
    return {
        "sp_fp": str(manifest.get("sp_sha1") or "")[:FP_CHARS],
        "cards_fp": str(manifest.get("cards_sha1") or "")[:FP_CHARS],
        "skills_fp": str(manifest.get("skills_sha1") or "")[:FP_CHARS],
        "tools_fp": str(manifest.get("tools_sha1") or "")[:FP_CHARS],
        "manifest_fp": str(manifest.get("manifest_fp") or ""),
    }


def record_summary(variant: str, fingerprints: dict, diag: dict) -> None:
    """One opt-in, content-free LangSmith run. No graph inputs, IDs, messages or tool arguments."""
    try:
        from datetime import UTC, datetime, timedelta

        from langsmith.run_trees import RunTree

        usage = diag.get("usage") or {}
        budget = diag.get("budget") or {}
        run = RunTree(
            name="yishu.chat",
            start_time=datetime.now(UTC) - timedelta(milliseconds=int(diag.get("latency_ms") or 0)),
            run_type="chain",
            inputs={},
            tags=[variant],
            extra={"metadata": {k: fingerprints[k] for k in ("sp_fp", "manifest_fp")}},
        )
        run.end(
            outputs={
                "model_calls": int(budget.get("model_calls") or diag.get("llm_calls") or 0),
                "cost_usd": float(budget.get("cost_usd") or 0) if budget.get("cost_known") else None,
                "tool_calls": int(diag.get("tool_calls") or 0),
                "tokens_in": int(usage.get("tokens_in") or 0),
                "tokens_out": int(usage.get("tokens_out") or 0),
            }
        )
        run.post()
    except Exception as exc:
        import logging

        logging.getLogger(__name__).warning("LangSmith summary unavailable: %s", type(exc).__name__)


def safe_fingerprints(variant: str = "B") -> dict[str, str]:
    """`prompt_fingerprints()` 的**永不抛异常**版本（`/health` 与摘要用）。

    指纹是诊断信息：算不出来应当显示为空，而不是让探活接口 500。
    """
    try:
        return prompt_fingerprints(variant)
    except Exception:  # noqa: BLE001 —— 诊断信息不能变成故障源
        return {
            "sp_fp": "",
            "cards_fp": "",
            "skills_fp": "",
            "tools_fp": "",
            "manifest_fp": "",
        }


__all__ = [
    "AGENT_ROOT",
    "FP_CHARS",
    "LLM_CONFIG",
    "PERSONA_SERVICE",
    "REPO_ROOT",
    "SKILLS_DIR",
    "compute_manifest",
    "prompt_fingerprints",
    "reset_manifest_cache",
    "safe_fingerprints",
]
