"""backend HTTP 边界替身（只替换 httpx.Client，不替换被测工具/client 本体）。

用途：6 个记忆工具已经全部走 HTTP 契约，单测不应再依赖本地旧表；这里在
``clients.backend_client`` 的**下游**提供一个最小但忠实的 backend，记录请求头、
校验 evidence、按 entry_id 幂等、软删除，并给出 Recall Kernel 的三态字段。
"""

from __future__ import annotations

import re
from typing import Any

_ENTRY_ID_RE = re.compile(r"^m_[0-9a-f]{12}$")
_ALLOWED_EVIDENCE = {"message_id", "user_statement", "content_id", "event_id", "agent_evidence"}
_SELF_REPORTED = {"llm", "llm_self_report", "self_reported", "model", "ai", "generated", "fabricated"}


class StubResponse:
    """最小 httpx.Response 替身。"""

    def __init__(self, data: dict[str, Any], status_code: int = 200) -> None:
        self._data = {"data": data}
        self.status_code = status_code
        self.text = ""

    def json(self) -> dict[str, Any]:
        return self._data


class StubBackendHTTP:
    """替换 ``httpx.Client``；每个测试类通过 ``reset()`` 隔离状态。"""

    store: dict[str, dict[str, Any]] = {}
    calls: list[dict[str, Any]] = []
    update_ops: dict[str, str] = {}
    search_status: str = "grounded"
    search_gap: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.store = {}
        cls.calls = []
        cls.update_ops = {}
        cls.search_status = "grounded"
        cls.search_gap = []

    def __init__(self, **_kwargs: Any) -> None:
        pass

    def __enter__(self) -> StubBackendHTTP:
        return self

    def __exit__(self, *_exc: Any) -> bool:
        return False

    def request(
        self,
        method: str,
        url: str,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> StubResponse:
        type(self).calls.append(
            {"method": method.upper(), "url": url, "json": json or {}, "params": params or {}, "headers": headers or {}}
        )
        path = url.split("8010")[-1] if "8010" in url else url
        method = method.upper()

        acting_user = str((headers or {}).get("X-On-Behalf-Of") or "")

        if method == "GET" and path == "/api/v1/memory/agent":
            entries = [
                {k: v for k, v in item.items() if k != "_user_id"}
                for item in type(self).store.values()
                if acting_user and item.get("_user_id") == acting_user
            ]
            return StubResponse(
                {
                    "status": "ok",
                    "entries": entries,
                    "narrative": [],
                    "stats": {"status": "ok", "total_entries": len(entries), "active_entries": len(entries)},
                    "digest": "",
                    "corrections": [],
                    "asset_index": [],
                    "note": "",
                }
            )
        if method == "POST" and path == "/api/v1/memory/agent":
            body = dict(json or {})
            entry_id = str(body.get("entry_id") or "")
            if not _ENTRY_ID_RE.match(entry_id):
                return StubResponse({"status": "rejected", "reason": "invalid_entry_id"})
            if body.get("op") == "update_summary":
                # T17b：显式更新路径，只覆盖 summary；不传 text/evidence 也能成功。
                row = type(self).store.get(entry_id)
                if row is None:
                    return StubResponse({"status": "rejected", "results": [{"reason": "entry_not_found"}]})
                if row.get("_user_id") != acting_user:
                    return StubResponse({"status": "rejected", "results": [{"reason": "foreign_entry"}]})
                if row.get("valid_to"):
                    return StubResponse({"status": "rejected", "results": [{"reason": "entry_closed"}]})
                new_summary = str(body.get("summary") or "").strip()
                if not new_summary:
                    return StubResponse({"status": "rejected", "results": [{"reason": "empty_summary"}]})
                op_id = str(body.get("operation_id") or "")
                if type(self).update_ops.get(op_id) == entry_id:
                    return StubResponse(
                        {
                            "status": "idempotent",
                            "entry_id": entry_id,
                            "results": [
                                {
                                    "entry_id": entry_id,
                                    "status": "idempotent",
                                    "summary": row["summary"],
                                    "evidence_reused": True,
                                }
                            ],
                        }
                    )
                row["summary"] = new_summary
                type(self).update_ops[op_id] = entry_id
                return StubResponse(
                    {
                        "status": "updated",
                        "entry_id": entry_id,
                        "results": [
                            {
                                "entry_id": entry_id,
                                "status": "updated",
                                "summary": new_summary,
                                "evidence_reused": True,
                            }
                        ],
                    }
                )
            evidence = body.get("evidence") or []
            valid_evidence = [
                e
                for e in evidence
                if isinstance(e, dict)
                and str(e.get("type") or "") in _ALLOWED_EVIDENCE
                and str(e.get("type") or "") not in _SELF_REPORTED
                and e.get("id")
            ]
            if not valid_evidence:
                return StubResponse({"status": "rejected", "reason": "evidence_required"})
            if entry_id in type(self).store:
                return StubResponse({"status": "idempotent", "entry_id": entry_id, "idempotent": True, "written": 0})
            body["_user_id"] = acting_user
            type(self).store[entry_id] = body
            return StubResponse({"status": "ok", "entry_id": entry_id, "idempotent": False, "written": 1})
        if method == "DELETE" and path.startswith("/api/v1/memory/agent/"):
            entry_id = path.rsplit("/", 1)[-1]
            row = type(self).store.get(entry_id)
            if row is None or row.get("_user_id") != acting_user:
                return StubResponse({"entry_id": entry_id, "deleted": False})
            if row.get("valid_to"):
                return StubResponse({"entry_id": entry_id, "deleted": True, "idempotent": True})
            row["valid_to"] = "2026-01-01"
            if params and params.get("superseded_by"):
                row["superseded_by"] = params["superseded_by"]
            return StubResponse(
                {
                    "entry_id": entry_id,
                    "deleted": True,
                    "soft": True,
                    "valid_to": row["valid_to"],
                    "superseded_by": row.get("superseded_by"),
                }
            )
        if method == "POST" and path == "/api/v1/search/agent":
            query = str((json or {}).get("q") or "")
            hits = []
            for idx, (entry_id, row) in enumerate(type(self).store.items()):
                if not acting_user or row.get("_user_id") != acting_user:
                    continue
                text = str(row.get("text") or "")
                if not query or query in text:
                    hits.append(
                        {
                            "cite_as": f"S{idx + 1}",
                            "column": "S",
                            "source_kind": "original",
                            "evidence_id": str((row.get("evidence") or [{}])[0].get("id") or ""),
                            "channel": "ledger",
                            "snippet": text[:80],
                            "entry_id": entry_id,
                            "content_id": "",
                            "score": 1.0 - idx * 0.01,
                            "rrf_score": 1.0 - idx * 0.01,
                            "rrf_rank": idx + 1,
                            "time_weight": 1.0,
                            "text": text,
                            "taken_at": row.get("valid_from"),
                            "trace": {},
                        }
                    )
            return StubResponse(
                {
                    "status": type(self).search_status,
                    "hits": hits,
                    "summaries": [],
                    "gap": list(type(self).search_gap),
                    "gaps": list(type(self).search_gap),
                    "clarify": None,
                    "reason": "rrf",
                    "trace": [],
                    "sensitive_filtered": False,
                    "total": len(hits),
                    "has_more": False,
                    "latency_ms": 1,
                    "degraded": False,
                    "query": query,
                    "intent": "auto",
                }
            )
        if method == "POST" and path == "/api/v1/contents/agent":
            return StubResponse({"id": "c-1"})
        if method == "DELETE" and path.startswith("/api/v1/contents/agent/by-cgid/"):
            return StubResponse({"deleted": True})
        return StubResponse({"error": f"unexpected {method} {path}"}, status_code=404)
