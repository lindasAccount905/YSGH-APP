"""人际关系读写两工具（第25项 T04）：英文工具名 + 中文参数值。

设计约束（定稿 §六 / 增量架构 §3-§4）：
  * 只经 ``clients.backend_client`` 的 HTTP 契约；agent 侧不读库、不推导派生字段。
  * 写前由 sp 口头复述确认；工具没有 ``confirmed`` 入参、无二阶段协议。
  * ``epistemic`` 不入参，后端恒 ``user_confirmed``；``idempotency_key`` 由工具生成。
  * 403 / 422 由工具降级成诚实的 rejected 结果，不伪装成成功或空数据。

取值域常量与 T01 ``app/ports/person_relations.py`` 逐项对齐。agent 侧没有 backend
的 sys.path，故在此放一份扁平镜像；``tests/agentv3/test_person_tools.py`` 锁定其值，
backend 侧 ``test_shared_contract_parity.py`` 锁定 wire 字段集，两侧同时漂移会被抓到。
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

from langchain.tools import tool

from clients.backend_client import BackendError, get_backend_client

logger = logging.getLogger(__name__)

# ── T01 ports 取值域镜像（中文标签值；英文默认码仅两个内部值）────────────────
ORIGINS: tuple[str, ...] = (
    "血缘",
    "姻亲",
    "地缘",
    "业缘",
    "学缘",
    "趣缘",
    "拟制",
    "制度服务",
    "数字算法",
    "其他未知",
)
ORIGIN_DEFAULT = "other_unknown"
SIDES: tuple[str, ...] = ("直系", "内", "外", "配偶方", "拟制内", "不适用")
SIDE_DEFAULT = "na"
EXCHANGE_AXES: tuple[str, ...] = ("instrumental", "affective", "obligation", "actual")
PHASE_EVENTS: tuple[str, ...] = ("亲近↑", "疏远↓", "断交", "回暖", "重新联系", "冲突", "和解")
RETURN_HOMOGENEITY: tuple[str, ...] = ("同质", "混合", "异质")
RETURN_TIMING: tuple[str, ...] = ("即时", "延后", "长期")
ORIENTATIONS: tuple[str, ...] = (
    "顾人|顾己",
    "真情|功利",
    "自愿|被动",
    "谦让|争取",
    "救助|冷漠",
    "热情|冷淡",
)
MAX_TYPE_LABEL = 10
MAX_ORIENTATIONS = 6
MAX_PHASE_EVENTS = 50
MAX_NOTE_CHARS = 200
UNEVALUATED = "未评估"

UNAUTHORIZED_HINT = "未授权，去设置开启 personalization"
INVALID_HINT = "参数不合法"


def _idempotency_key(display_name: str, supplied: str = "") -> str:
    """工具内部生成 ≥8 位幂等键：display_name + 时间戳哈希；显式实参优先（重试用）。"""
    key = (supplied or "").strip()
    if key:
        return key[:64]
    raw = f"{display_name.strip()}|{datetime.now(UTC).isoformat()}".encode()
    return "p_" + hashlib.sha256(raw).hexdigest()[:16]


def _unauthorized(exc: BackendError) -> bool:
    """403 由 status_code 判定，不靠文案匹配（归一化异常只带 kind/status_code）。"""
    return int(getattr(exc, "status_code", 0) or 0) == 403


def _rejected(reason: str, status: str = "rejected") -> str:
    return json.dumps(
        {"status": status, "person_id": "", "effective_state": UNEVALUATED, "reason": reason},
        ensure_ascii=False,
    )


@tool
def list_persons(limit: int = 50) -> str:
    """读已记录的人物关系。

    **什么时候必须用**：用户问“我记过哪些人”“你还记得谁”“我妈的记录里有啥”，
    或准备 record_person 前查重时，**必须调用本工具**——不要凭对话上下文回答。
    上下文里只有本轮提到的人，不是完整名单；凭记忆答会把“记过 5 个”说成“只记了 1 个”。

    Args:
        limit: 1~100，默认 50。

    Returns:
        JSON：items 为人物数组（含 origin/closeness/side/effective_state 等），
        suppressed 只在未授权或服务不可用时非空。

    未授权与「确实没有人物」现在是**可区分**的：后端未授权返回 403（此前错误地
    返回 200 + 空数组），本工具据此把 suppressed 置为未授权提示；而 200 + [] 才是
    真的没人，suppressed 为空。所以 suppressed 非空时可以直接说「我这儿没开权限」，
    请用户去设置里开启 personalization；suppressed 为空且 items 为空才说「没记下的人」。
    这里只列生活里的人；角色卡名字不写入 persons，也不在这个列表里。
    """
    try:
        count = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        count = 50
    try:
        response = get_backend_client().list_persons(limit=count)
    except BackendError as exc:
        reason = UNAUTHORIZED_HINT if _unauthorized(exc) else f"人物服务暂不可用（{exc.kind}）"
        logger.warning("person list degraded: %s", exc.kind)
        return json.dumps({"items": [], "suppressed": reason}, ensure_ascii=False)
    items = response.data if isinstance(response.data, list) else []
    return json.dumps({"items": items, "suppressed": ""}, ensure_ascii=False)


@tool
def record_person(
    display_name: str | None = None,
    person_id: str | None = None,
    mode: str = "create",
    confirmed_real_person: bool = False,
    kin_term: str | None = None,
    preferred_address: str | None = None,
    origin: str | None = None,
    type_label: list[str] | None = None,
    closeness: int | None = None,
    closeness_overridden: bool | None = None,
    generation_delta: int | None = None,
    rank: str | None = None,
    side: str | None = None,
    exchange: dict[str, Any] | None = None,
    phase_state: dict[str, Any] | None = None,
    phase_events: list[dict[str, Any]] | None = None,
    valid_from: str | None = None,
    valid_to: str | None = None,
    relation: str | None = None,
    idempotency_key: str = "",
) -> str:
    """记一个人，或改一个已经记过的人。

    两种模式：
    - mode="create"：新建；先查同名，已存在则返回 status="exists" + person_id，
      不静默覆盖。用户确认要改后，再用 mode="update" + person_id 调用。
    - mode="update"：只改显式传入的字段；person_id 必填，未传字段不动。

    Args:
        display_name: 用户原话里的称呼；create 模式必填，update 模式可改称呼。
        person_id: update 模式必填；create 模式不传。
        mode: create / update。
        confirmed_real_person: 名字和角色卡重名时，用户明确说“我生活里真有这个人”才传 true。
        kin_term: 中文称呼（三舅、老伴），只存原话。
        preferred_address: 助手该怎么称呼他（"老妈""老爷子"），与 kin_term 分开；没有就不传。
        origin: 怎么认识的：血缘/姻亲/地缘/业缘/学缘/趣缘/拟制/制度服务/数字算法/其他未知。
        type_label: 开放标签，最多 10 条。
        closeness: 0~9，越小越近；留空表示未评估。
        closeness_overridden: 用户亲自改过亲疏就传 true。
        generation_delta: +1 长辈 / -1 晚辈 / 0 平辈。
        side: 直系/内/外/配偶方/拟制内/不适用。
        exchange: 相处靠什么成分，四个都要给、各 0~4。
        phase_state: 现在算什么，如 {"state": "已婚"}。
        phase_events: 关系变动数组，类型取 亲近↑/疏远↓/断交/回暖/重新联系/冲突/和解。
        valid_from / valid_to: 有效期，YYYY-MM-DD。
        relation: 必须英文码：family/friend/colleague/classmate/other。
        idempotency_key: 不填，工具自己生成。

    Returns:
        status=ok 或 exists；含 person_id 与 effective_state（直接念给用户）。
        status=rejected 时 reason 说明原因：未授权 / 角色卡名字 / 参数不合法 / 服务不可用。
    """
    action = (mode or "create").strip().lower()
    if action not in {"create", "update"}:
        return _rejected("mode 只能是 create 或 update")

    if action == "create":
        name = (display_name or "").strip()
        if not name:
            return _rejected(INVALID_HINT)
        # 先查同名：已记过的人不重复写，交给模型问用户是否更新。
        try:
            listed = get_backend_client().list_persons(limit=100)
            items = listed.data if isinstance(listed.data, list) else []
        except BackendError as exc:
            if _unauthorized(exc):
                return _rejected(UNAUTHORIZED_HINT)
            # 查重都查不了就不新建：宁可让用户稍后重试，也不冒重复写入的风险。
            logger.warning("person duplicate check unavailable: %s", exc.kind)
            return _rejected(f"人物服务暂不可用（{exc.kind}），这次没有新建")
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("display_name") or "").strip() != name:
                continue
            return json.dumps(
                {
                    "status": "exists",
                    "person_id": str(item.get("person_id") or ""),
                    "effective_state": str(item.get("effective_state") or UNEVALUATED),
                    "reason": "same_name_exists",
                    "hint": "已记过同名的人；要改称呼/关系请用 mode=update + person_id，不静默覆盖。",
                },
                ensure_ascii=False,
            )

        payload: dict[str, Any] = {
            "display_name": name,
            "confirmed_real_person": bool(confirmed_real_person),
            "idempotency_key": _idempotency_key(name, idempotency_key),
            "relation": relation or "other",
            "kin_term": kin_term,
            "preferred_address": preferred_address,
            "origin": origin or ORIGIN_DEFAULT,
            "type_label": list(type_label or []),
            "closeness": closeness,
            "closeness_overridden": bool(closeness_overridden),
            "generation_delta": int(generation_delta or 0),
            "rank": rank,
            "side": side or SIDE_DEFAULT,
            "exchange": exchange,
            "phase_state": phase_state,
            "phase_events": list(phase_events or []),
            "valid_from": valid_from,
            "valid_to": valid_to,
        }
    else:
        if not person_id:
            return _rejected("update 模式必须给 person_id")
        payload = {}
        if display_name is not None:
            name = display_name.strip()
            if not name:
                return _rejected(INVALID_HINT)
            payload["display_name"] = name
        for key, value in (
            ("kin_term", kin_term),
            ("preferred_address", preferred_address),
            ("origin", origin),
            ("type_label", type_label),
            ("closeness", closeness),
            ("closeness_overridden", closeness_overridden),
            ("generation_delta", generation_delta),
            ("rank", rank),
            ("side", side),
            ("exchange", exchange),
            ("phase_state", phase_state),
            ("phase_events", phase_events),
            ("valid_from", valid_from),
            ("valid_to", valid_to),
            ("relation", relation),
        ):
            if value is not None:
                payload[key] = value
        if not payload:
            return _rejected("update 模式没有要改的字段")

    try:
        response = (
            get_backend_client().update_person(person_id, payload)
            if action == "update"
            else get_backend_client().record_person(payload)
        )
    except BackendError as exc:
        if _unauthorized(exc):
            return _rejected(UNAUTHORIZED_HINT)
        status_code = int(getattr(exc, "status_code", 0) or 0)
        if status_code == 409:
            return _rejected("这是角色卡名字，不算生活里的人；如果生活里真有同名的人，请显式确认")
        if status_code == 404:
            return _rejected("没有找到这条人物记录")
        if status_code == 422 or getattr(exc, "kind", "") == "contract":
            return _rejected(INVALID_HINT)
        logger.warning("person record unavailable: %s", exc.kind)
        return _rejected(f"人物服务暂不可用（{exc.kind}）")
    data = response.data if isinstance(response.data, dict) else {}
    return json.dumps(
        {
            "status": "ok",
            "person_id": str(data.get("person_id", "")),
            "effective_state": str(data.get("effective_state", UNEVALUATED)),
            "reason": "",
        },
        ensure_ascii=False,
    )


__all__ = ["list_persons", "record_person"]
