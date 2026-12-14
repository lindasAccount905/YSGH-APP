"""回填 memory_entries 的 category / mood / topics（2026-11-30）。

新写入路径已经直接落这三列；历史行只有 App 镜像 ``contents.extra`` 里有标签。
本脚本按 ``client_generated_id = agent-memory-<entry_id>`` 精确回填，只填空值，
不覆盖已有数据；未找到镜像的行保持「未分类/未标注」。

用法（backend 目录下）：

    PYTHONPATH=. .venv/bin/python scripts/backfill_memory_entry_tags.py --dry-run
    PYTHONPATH=. .venv/bin/python scripts/backfill_memory_entry_tags.py
"""
from __future__ import annotations

import argparse
import sys

from app.db.models.content import Content
from app.db.models.memory import MemoryEntry
from app.db.session import SessionLocal
from sqlalchemy import select

PREFIX = "agent-memory-"


def _entry_id_from_content(row: Content) -> str:
    extra = row.extra if isinstance(row.extra, dict) else {}
    explicit = str(extra.get("agent_memory_id") or "").strip()
    if explicit:
        return explicit
    client_id = str(row.client_generated_id or "").strip()
    return client_id[len(PREFIX):] if client_id.startswith(PREFIX) else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db = SessionLocal()
    scanned = updated = missing = skipped = 0
    try:
        rows = list(
            db.execute(
                select(Content).where(
                    Content.source == "agent",
                    Content.client_generated_id.like(f"{PREFIX}%"),
                )
            ).scalars()
        )
        for content in rows:
            scanned += 1
            entry_id = _entry_id_from_content(content)
            if not entry_id:
                missing += 1
                continue
            entry = db.get(MemoryEntry, entry_id)
            if entry is None:
                missing += 1
                continue
            extra = content.extra if isinstance(content.extra, dict) else {}
            category = str(extra.get("category") or "").strip() or None
            mood = str(extra.get("mood") or "").strip() or None
            raw_topics = extra.get("topics") or []
            topics = [str(t).strip() for t in raw_topics if str(t).strip()] if isinstance(raw_topics, list) else []
            changed = False
            if entry.category is None and category:
                entry.category = category[:50]
                changed = True
            if entry.mood is None and mood:
                entry.mood = mood[:20]
                changed = True
            if not entry.topics and topics:
                entry.topics = topics
                changed = True
            if changed:
                updated += 1
            else:
                skipped += 1
        if args.dry_run:
            db.rollback()
        else:
            db.commit()
    finally:
        db.close()

    print({
        "scanned": scanned,
        "updated": updated,
        "missing": missing,
        "skipped": skipped,
        "dry_run": bool(args.dry_run),
    })
    return 0


if __name__ == "__main__":
    sys.exit(main())
