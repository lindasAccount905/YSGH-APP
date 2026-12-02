"""Chat dynamic prompt payload builders (2026-11-28).

Why a separate module: ``chat.py`` is already at the filesize ratchet, and these
two builders are pure projections. They contain no route state and no LLM logic.

Privacy boundaries:
  · environment only carries date/timezone (facts), never user id / device id;
  · memory snapshot only carries the agent-facing narrative text + valid_from,
    never entry_id / user_id / vaulted asset ids.
"""
from __future__ import annotations

import logging

from typing import Any

from app.core.timeutil import app_local_tz_name, local_now
from app.ports.memory import MemorySnapshot

MAX_RECENT_MEMORIES = 5
MAX_MEMORY_TEXT_CHARS = 200


def environment_payload() -> dict[str, Any]:
    """本轮环境事实：应用本地日期 + 时区（不猜平台/能力）。"""
    now = local_now()
    return {
        "local_date": now.date().isoformat(),
        "timezone": app_local_tz_name(),
    }


def memory_snapshot_payload(snapshot: MemorySnapshot | None) -> dict[str, Any] | None:
    """把 canonical MemorySnapshot 投影成 prompt 可见的最小形状。

    ``status`` / ``note`` 原样保留（三态与 read model 同源）；``recent`` 只取
    narrative 最近 5 条，按 valid_from + 原句。digest 不在这里重复注入——它
    已由 persona.profile_digest 走 consent gate 单独注入。
    """
    if snapshot is None:
        return None
    recent: list[dict[str, str]] = []
    for episode in snapshot.narrative[:MAX_RECENT_MEMORIES]:
        text = str(episode.text or "").strip()
        if not text:
            continue
        recent.append(
            {
                "text": text[:MAX_MEMORY_TEXT_CHARS],
                "valid_from": str(episode.valid_from or "").strip()[:32],
            }
        )
    return {
        "status": str(snapshot.status),
        "note": str(snapshot.note or "").strip()[:64],
        "recent": recent,
    }


MAX_KIN_TERMS = 8


def kin_terms_payload(persons) -> list[dict[str, str]]:
    """P-10：把人物表压成"关系词 → 名字"的对照，最多 8 条。

    只取 ``kin_term`` 与 ``display_name`` 都非空的行：没有关系词的 person 进
    prompt 只会让模型多猜一次。**不在这里决定叫法**——模型看到对照后沿用
    用户的说法，避免把"我妈"升级成"阿姨"。
    """
    rows: list[dict[str, str]] = []
    for person in persons or []:
        kin = str(getattr(person, "kin_term", "") or "").strip()
        name = str(getattr(person, "display_name", "") or "").strip()
        if kin and name:
            rows.append({"kin_term": kin[:40], "display_name": name[:40]})
        if len(rows) >= MAX_KIN_TERMS:
            break
    return rows


logger = logging.getLogger(__name__)


def kin_terms_for(db, user_id: str) -> list[dict[str, str]]:
    """读称谓表；读失败只降级为空，不打断对话。"""
    try:
        from app.infra.person import DbPersonAdapter

        return kin_terms_payload(DbPersonAdapter(db).list(user_id, limit=20))
    except Exception:  # noqa: BLE001 —— 称谓是增强信息，不能成为对话故障源
        logger.exception("称谓表读取失败 user=%s", user_id)
        return []


__all__ = ["environment_payload", "kin_terms_for", "kin_terms_payload", "memory_snapshot_payload"]
