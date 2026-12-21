"""P-01：按现有 SP 的 8 个块读文件并拼装。

顺序由 `agent/config/prompts/sp/manifest.json` 的 `order` 固定；拼装方式与
原单块 `sp` 逐字一致（块之间 `\n\n`，块尾换行归一）。任何块超出自己的
`budget_chars` 直接 fail-closed——预算不是建议，是门禁。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

SP_DIR = Path(__file__).resolve().parents[2] / "config" / "prompts" / "sp"
MANIFEST = SP_DIR / "manifest.json"


class SpBudgetError(RuntimeError):
    """某块超出独立预算；应更新 manifest 的 budget 并走 prompt gate。"""


@lru_cache(maxsize=8)
def hub_prompt(identifier: str) -> tuple[str, str]:
    """Fetch a pinned, static LangSmith text prompt without loading executable objects."""
    from langsmith import Client

    _, _, revision = identifier.rpartition(":")
    if not (8 <= len(revision) <= 64 and all(c in "0123456789abcdef" for c in revision)):
        raise ValueError("Pin a LangSmith prompt commit, not a mutable alias")
    commit = Client(timeout_ms=3000).pull_prompt_commit(identifier, include_model=False)
    spec = commit.manifest
    if not commit.commit_hash.startswith(revision) or spec.get("id", [])[-1:] != ["PromptTemplate"]:
        raise ValueError("Expected a verified static PromptTemplate")
    args = spec["kwargs"]
    text = args["template"]
    if args.get("input_variables") or not isinstance(text, str) or not text.strip() or len(text) > 13500:
        raise SpBudgetError("Expected a non-empty static base prompt within the prompt budget")
    return text, commit.commit_hash


def _blocks() -> list[dict]:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    blocks = data.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise SpBudgetError("SP manifest 为空")
    return sorted(blocks, key=lambda item: int(item["order"]))


def load_sp() -> str:
    """返回与拆分前字节一致的完整 SP；缺文件/超预算则抛出。"""
    parts: list[str] = []
    for item in _blocks():
        path = SP_DIR / str(item["file"])
        text = path.read_text(encoding="utf-8").rstrip("\n")
        budget = int(item.get("budget_chars") or 0)
        if budget and len(text) > budget:
            raise SpBudgetError(f"{item['file']} 超预算：{len(text)} > {budget}")
        parts.append(text)
    return "\n\n".join(parts)


def sp_mtime() -> float:
    """所有块文件与 manifest 的最新 mtime；供 `_prompt_state` 失效缓存。"""
    paths = [MANIFEST, *[SP_DIR / str(item["file"]) for item in _blocks()]]
    return max((path.stat().st_mtime for path in paths if path.exists()), default=0.0)
