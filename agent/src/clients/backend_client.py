"""Agent → backend 统一 HTTP 客户端（T10）。

设计约束（开发计划 §1 / WBS T10）：

* agent 进程内**不得**出现 Qdrant client / COS client / canonical 表 ORM import；
  所有记忆读写与召回只经本客户端的 HTTP 契约。
* 6 个记忆工具共用一份 ``base_url`` / 鉴权头 / 超时 / 错误归一化，避免六份
  httpx 样板各自漂移。
* ``X-On-Behalf-Of`` **每轮从 request_context 取**（fail-closed），不接受模型
  自报的用户身份；令牌口径复用 ``yishu.security.backend_channel_token`` 唯一真源。

错误分层（供工具层做诚实的降级/拒绝，而不是把失败伪装成空结果）：

* ``BackendUnavailable`` —— 未配置 / 鉴权失败 / 超时 / 网络 / 5xx：主路径失败，
  只有 ``search_memories`` 允许显式降级到本地 ilike 且必须标 ``degraded=true``。
* ``BackendContractError`` —— 422 等请求形状错误：说明 agent 发错字段，必须暴漏。
* ``BackendResponse`` —— 200 的统一结果；``data.status`` 的语义由各工具自行解释
  （例如 ``rejected`` / ``idempotent`` / ``unavailable`` 都是 200）。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from yishu.context import request_context
from yishu.security import backend_channel_token

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://127.0.0.1:8010"
DEFAULT_TIMEOUT_S = 6.0
DEFAULT_TIMEOUT_ENV_KEYS = ("AGENT_BACKEND_TIMEOUT_S", "AGENT_BACKEND_SEARCH_TIMEOUT_S")


class BackendError(RuntimeError):
    """backend 调用失败的归一化基类。"""

    def __init__(self, message: str, *, kind: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


class BackendUnavailable(BackendError):
    """backend 不可用（配置/鉴权/网络/超时/5xx）。"""

    def __init__(self, message: str, *, kind: str = "unavailable", status_code: int = 0) -> None:
        super().__init__(message, kind=kind, status_code=status_code)


class BackendContractError(BackendError):
    """请求形状不被 backend 接受（422）；属于 agent 侧契约 bug。

    ``details`` 透传 backend 422 响应体的 details 段。用途：C2 空收藏由 backend
    以 422 + ``details={"status": "empty"}`` 回报（不带 data 信封），工具层据此
    说"没有可导出内容"而不是笼统的"服务暂不可用"。其余 422 仍按契约错误处理。
    """

    def __init__(self, message: str, *, status_code: int = 422, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, kind="contract", status_code=status_code)
        self.details = details or {}


class BackendRejected(BackendError):
    """后端用 4xx 表达的业务拒绝（不是端点缺失）。

    为什么单独一类：后端大量用 404 表达"这条记录不存在"（如 `CONTENT_010 收藏不存在`）。
    以前一律映射成 ``BackendUnavailable(kind="http")``，工具就说"端点不可用 / 功能没上线"，
    把"这条收藏没了"说成"这功能没做"——对用户是错误信息（2026-11-30 实测）。
    """

    def __init__(self, message: str, *, code: str = "", detail: str = "", status_code: int = 0) -> None:
        super().__init__(message, kind="rejected", status_code=status_code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class BackendResponse:
    """归一化后的 200 响应；``data`` 是 wire envelope 的 ``data`` 段。"""

    status_code: int
    # 第25项：GET /persons/agent 返回 ApiResponse[list[...]]，其余端点仍为 dict。
    data: dict[str, Any] | list[Any]


def _env_timeout() -> float:
    """超时口径：新变量优先，旧搜索超时变量兜底，最后默认 6 秒。"""
    for key in DEFAULT_TIMEOUT_ENV_KEYS:
        raw = (os.getenv(key) or "").strip()
        if not raw:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return DEFAULT_TIMEOUT_S


def _env_base_url() -> str:
    return (os.getenv("AGENT_BACKEND_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")


def _current_user_id(user_id: str | None) -> str:
    """每轮用户身份：显式实参优先，否则从 ContextVar 取；缺失即拒绝（fail-closed）。

    这里绝不做 ``COZE_USER_ID`` 之类的全局兜底——那会把所有用户压进同一个
    ``X-On-Behalf-Of``，是跨用户串档的根源。
    """
    if user_id:
        return str(user_id)
    ctx = request_context.get()
    current = str(getattr(ctx, "user_id", "") or "") if ctx is not None else ""
    if not current:
        raise PermissionError("缺少 user_id，拒绝代执行 backend 请求（防止跨用户串档）")
    return current


class BackendClient:
    """六个记忆工具与增强镜像共用的唯一 backend HTTP 出口。"""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout_s: float | None = None,
    ) -> None:
        self.base_url = (base_url if base_url is not None else _env_base_url()).rstrip("/")
        self.token = (token if token is not None else backend_channel_token()).strip()
        self.timeout_s = float(timeout_s) if timeout_s is not None else _env_timeout()

    @property
    def configured(self) -> bool:
        """base_url 与共享令牌都在才算可用（本地无 backend 时走显式降级）。"""
        return bool(self.base_url and self.token)

    def _headers(self, user_id: str) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "X-Agent-Token": self.token,
            "X-On-Behalf-Of": user_id,
        }

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        user_id: str | None = None,
        expect_list: bool = False,
    ) -> BackendResponse:
        """发一个请求并归一化错误；``path`` 必须以 ``/`` 开头。

        ``expect_list=True`` 时接受信封 ``data`` 为数组（人物列表 GET）；默认仍
        要求 dict，老工具的 ``bad_response`` 判定口径不变。两态共用同一套鉴权、
        超时、403/422 归一化，不为列表另造一条 HTTP 路径。
        """
        if not self.configured:
            raise BackendUnavailable("backend_not_configured")
        if not path.startswith("/"):
            raise ValueError("backend path must start with '/'")
        acting_user = _current_user_id(user_id)

        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout_s) as http:
                response = http.request(
                    method.upper(),
                    url,
                    json=json_body,
                    params=params,
                    headers=self._headers(acting_user),
                )
        except httpx.TimeoutException as exc:
            raise BackendUnavailable(f"timeout:{path}", kind="timeout") from exc
        except httpx.HTTPError as exc:
            raise BackendUnavailable(f"network:{type(exc).__name__}", kind="network") from exc
        except Exception as exc:  # noqa: BLE001 —— 任何 httpx 配置异常都归一为不可用
            raise BackendUnavailable(f"client_error:{type(exc).__name__}", kind="client") from exc

        status = int(response.status_code)
        if status == 422:
            # 422 响应体不带 data 信封，但业务错误（如 C2 空收藏）会把状态放在
            # details 段；取出来交给工具层做三态判断，取不到就当普通契约错误。
            details: dict[str, Any] = {}
            try:
                payload = response.json()
                if isinstance(payload, dict) and isinstance(payload.get("details"), dict):
                    details = payload["details"]
            except (ValueError, TypeError):
                pass
            raise BackendContractError(f"contract_422:{path}", details=details)
        if status in (401, 403, 404, 503) or status >= 500:
            # 404 有两种：路由不存在（端点没上线）与"这条记录不存在"（业务拒绝）。
            # 后者响应体带 `code`（如 CONTENT_010），必须区分，否则会把业务结果说成功能缺失。
            if status == 404:
                try:
                    payload = response.json()
                except (ValueError, TypeError):
                    payload = None
                if isinstance(payload, dict) and payload.get("code"):
                    raise BackendRejected(
                        f"domain_404:{path}",
                        code=str(payload.get("code") or ""),
                        detail=str(payload.get("message") or ""),
                        status_code=status,
                    )
            raise BackendUnavailable(f"http_{status}:{path}", kind="http", status_code=status)
        if status != 200:
            raise BackendUnavailable(f"http_{status}:{path}", kind="http", status_code=status)
        try:
            envelope = response.json()
        except (ValueError, TypeError) as exc:
            raise BackendUnavailable(f"bad_response:{path}", kind="bad_response") from exc
        if not isinstance(envelope, dict):
            raise BackendUnavailable(f"bad_response:{path}", kind="bad_response")
        data = envelope.get("data")
        if expect_list:
            if not isinstance(data, list):
                raise BackendUnavailable(f"bad_response:{path}", kind="bad_response")
        elif not isinstance(data, dict):
            raise BackendUnavailable(f"bad_response:{path}", kind="bad_response")
        return BackendResponse(status_code=status, data=data)

    # ------------------------------------------------------------------ memory
    def write_memory(self, entry: dict[str, Any]) -> BackendResponse:
        """单条写入（后端接受单条旧形状并自动包成一项）。

        wire 模型是 ``extra=forbid``：只允许契约里列出的字段。纠正旧条目时
        走 ``supersedes``（旧 entry_id），由后端在同一事务里写新行 + 关旧行。
        """
        return self.request("POST", "/api/v1/memory/agent", json_body=entry)

    def delete_memory(self, entry_id: str, superseded_by: str = "") -> BackendResponse:
        """软删除 + 替代链；``superseded_by`` 为空则只关闭 ``valid_to``。"""
        params = {"superseded_by": superseded_by} if superseded_by else None
        return self.request("DELETE", f"/api/v1/memory/agent/{entry_id}", params=params)

    def read_memory(self, limit: int | None = None) -> BackendResponse:
        """canonical 读模型（entries + stats + narrative 快照）。

        ``limit`` 只作用于 ``entries``（1-100）；``narrative`` 快照恒定由后端
        的 NARRATIVE_LIMIT 控制，不随此参数变化（#46）。
        """
        params = {"limit": limit} if limit else None
        return self.request("GET", "/api/v1/memory/agent", params=params)

    def search(self, payload: dict[str, Any]) -> BackendResponse:
        """Recall Kernel；三态/gap/clarify 原样由工具层透传给模型。"""
        return self.request("POST", "/api/v1/search/agent", json_body=payload)

    # ------------------------------------------------------------------ 人际关系
    def list_persons(self, limit: int = 50) -> BackendResponse:
        """人物列表（GET）；``data`` 为数组，403 由 status_code 交给工具层降级。"""
        return self.request("GET", "/api/v1/persons/agent", params={"limit": limit}, expect_list=True)

    def record_person(self, payload: dict[str, Any]) -> BackendResponse:
        """显式 user_confirmed 写入（POST）；epistemic 不入参，后端恒定。"""
        return self.request("POST", "/api/v1/persons/agent", json_body=payload)

    def update_person(self, person_id: str, payload: dict[str, Any]) -> BackendResponse:
        """局部更新一个人（PATCH）；只传显式要改的字段。"""
        return self.request("PATCH", f"/api/v1/persons/agent/{person_id}", json_body=payload)

    # ----------------------------------------------------------------- 增强镜像
    def mirror_content(self, payload: dict[str, Any]) -> BackendResponse:
        """把记忆镜像成 App contents（既有增强能力，复用同一鉴权/超时口径）。"""
        return self.request("POST", "/api/v1/contents/agent", json_body=payload)

    def unmirror_content(self, client_generated_id: str) -> BackendResponse:
        """删除 App 侧镜像（按确定性键，幂等）。"""
        return self.request("DELETE", f"/api/v1/contents/agent/by-cgid/{client_generated_id}")

    # --------------------------------------------------------------- D1 / T2
    def find_file(
        self,
        q: str = "",
        content_type: str | None = None,
        limit: int = 10,
        content_id: str | None = None,
        include_text: bool = False,
    ) -> BackendResponse:
        """找回原件：默认只回卡片元数据，签票/原件取回留在 backend。

        #14：``include_text=True`` 时 backend 额外回已抽取正文（≤4000 字/份、
        ≤3 份），用于用户明确要求"总结/问答这份文件"；默认 False 不改变行为。
        """
        params: dict[str, Any] = {"q": q, "limit": limit}
        if content_type:
            params["content_type"] = content_type
        if content_id:
            params["content_id"] = content_id
        if include_text:
            params["include_text"] = "true"
        return self.request("GET", "/api/v1/contents/agent/file", params=params)

    def search_favorites(self, query: str = "", limit: int = 20) -> BackendResponse:
        """#50：搜 App 侧收藏（contents.extra.favorite_at），不是 knowledge_collections。"""
        return self.request(
            "GET",
            "/api/v1/contents/agent/favorites",
            params={"query": query, "limit": limit},
        )

    def list_recent_events(self, days: int = 30, limit: int = 20) -> BackendResponse:
        """#20：最近事件定位（event_id/标题/时间/条数），供"上次那趟旅行"类问题使用。"""
        return self.request(
            "GET",
            "/api/v1/events/agent",
            params={"days": days, "limit": limit},
        )

    def export_markdown(self, scope: str = "all", collection_ids: list[str] | None = None) -> BackendResponse:
        """C2（2026-11-28 新契约）：只发范围参数，正文由 backend 按 user 重查拼装。

        agent 进程不再持有收藏正文/对象存储凭据；backend 从服务间身份取 user，
        自己查 knowledge_collections → Markdown → 落存储 → 15min 签名 URL。
        ``collection_ids`` 空列表表示全部；``scope`` 默认 ``all``。
        """
        return self.request(
            "POST",
            "/api/v1/contents/agent/export",
            json_body={"scope": scope, "collection_ids": list(collection_ids or [])},
        )

    def link_collection_memory(self, collection_id: int, memory_id: str) -> BackendResponse:
        """C1：收藏↔记忆关联（写走 HTTP，授权闸在 backend）。"""
        return self.request(
            "POST",
            "/api/v1/contents/agent/collection-link",
            json_body={"collection_id": collection_id, "memory_id": memory_id},
        )

    def create_collection(self, payload: dict[str, Any]) -> BackendResponse:
        """B2 收藏写：user_id 由 backend 从服务间身份取，不进 payload。"""
        return self.request("POST", "/api/v1/contents/agent/collection", json_body=payload)

    def delete_collection(self, collection_id: int) -> BackendResponse:
        """B5 永久删：只删本人收藏，关联行由 DB 级联清理。"""
        return self.request("DELETE", f"/api/v1/contents/agent/collection/{collection_id}")


_CLIENT_CACHE: dict[tuple[str, str, float], BackendClient] = {}


def get_backend_client() -> BackendClient:
    """按当前配置拿共享客户端；配置变化（如测试改 env）自动重建。"""
    key = (_env_base_url(), backend_channel_token(), _env_timeout())
    client = _CLIENT_CACHE.get(key)
    if client is None:
        client = BackendClient(base_url=key[0], token=key[1], timeout_s=key[2])
        _CLIENT_CACHE[key] = client
    return client


__all__ = [
    "BackendClient",
    "BackendContractError",
    "BackendError",
    "BackendResponse",
    "BackendUnavailable",
    "get_backend_client",
]
