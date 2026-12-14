"""服务间共情判定端点。

为什么要有它：共情判定目前是纯规则（`app.domain.guard.empathy`），但**判定必须发生在
agent 生成回复的那一环**才能触发重写。放在 backend 的出口处（chat.py）只能"事后拦截"，
用户看到的是「你的消息被拦了」——这是最差的兜底（2026-11-30 实测：四条正常好回复被拦）。

所以这里把判定能力暴露给 agent：agent 在自己那套 output_validator 里调用本端点，
不过就把 `suggested_fix` 作为 issue 触发一次重写；重写仍不过则随回复一起放行，
由 backend 侧只对**安全类**（禁语/评判/诊断）硬拦。

单一真源：规则只写在 `app.domain.guard.empathy`，agent 不重复实现。
"""

from __future__ import annotations

from fastapi import Depends
from pydantic import BaseModel, Field

from app.api import make_router
from app.api.deps import agent_service_user
from app.db.models import User
from app.domain.guard.empathy import check_empathy
from app.schemas.common import ApiResponse

router = make_router(prefix="/api/v1/guard", tags=["guard-internal"])


class EmpathyCheckIn(BaseModel):
    user_text: str = Field(default="", max_length=4000)
    reply_text: str = Field(default="", max_length=8000)
    crisis: bool = False
    minor: bool = False


class EmpathyCheckOut(BaseModel):
    status: str
    codes: list[str] = Field(default_factory=list)
    #: 只有安全类（禁语/评判/诊断）才允许硬拦；name/acknowledge 属温度类，只提示重写。
    hard: bool = False
    suggested_fix: str = ""


@router.post("/empathy", response_model=ApiResponse[EmpathyCheckOut], include_in_schema=False)
def check_empathy_internal(
    req: EmpathyCheckIn,
    user: User = Depends(agent_service_user),  # noqa: ARG001 —— 仅用于服务间鉴权
) -> EmpathyCheckOut:
    verdict = check_empathy(
        req.user_text, req.reply_text, crisis=req.crisis, minor=req.minor
    )
    codes = [v.code for v in verdict.violations]
    # 前缀即类别：`taboo:` / `judge:` / `diagnosis:` 是安全类，必须拦；
    # `name:` / `acknowledge:` 是温度类，拦了反而伤体验（见模块 docstring）。
    hard = any(
        c.startswith(("taboo:", "judge:", "diagnosis:")) for c in codes
    )
    return ApiResponse(
        data=EmpathyCheckOut(
            status=verdict.status,
            codes=codes,
            hard=hard,
            suggested_fix=verdict.suggested_fix,
        )
    )
