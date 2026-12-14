"""sp 基座必须装得进 base 块预算（2026-12-01 加的守卫）。

背景：base 块是 `overflow="fail"`——sp 超一个字，**每个请求**都会抛
`PromptAssemblyError`。2026-12-01 就有一次把两个新工具的说明写进 sp，长度从
12594 涨到 12896，整套 agent 直接 500。

设计意图：sp 的预算是"刚好装下"，不是"随便涨"；新增工具说明应写进工具
docstring（模型看 schema）或技能，不要往 sp 里塞。
"""

from __future__ import annotations

import json
from pathlib import Path

from agents.prompt_layers import MAX_BASE_PROMPT_CHARS

AGENT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = AGENT_ROOT / "config" / "agent_llm_config.json"


def test_sp_fits_base_block_budget() -> None:
    sp = json.loads(CONFIG.read_text(encoding="utf-8"))["sp"]
    assert len(sp) <= MAX_BASE_PROMPT_CHARS, (
        f"sp 长度 {len(sp)} 超过 base 块预算 {MAX_BASE_PROMPT_CHARS}，"
        "装配会 fail-closed（每个请求 500）。"
        "新增工具说明请写进工具 docstring 或技能，不要往 sp 里加。"
    )


def test_sp_has_small_headroom_warning() -> None:
    """余量小于 100 字时提醒：不是失败，但下次改动几乎一定会撞线。"""
    sp = json.loads(CONFIG.read_text(encoding="utf-8"))["sp"]
    headroom = MAX_BASE_PROMPT_CHARS - len(sp)
    assert headroom >= 0
    if headroom < 100:
        # 只打印，不失败——留给 reviewer 看见
        print(f"[warn] sp 只剩 {headroom} 字余量，加字前先想清楚")
