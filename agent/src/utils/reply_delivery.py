"""Use this turn's write receipts for both the message and its cards."""

from __future__ import annotations

import os
import re
from typing import Literal

from langchain.agents.middleware import ModelResponse, wrap_model_call
from langchain.agents.structured_output import ProviderStrategy, StructuredOutputValidationError
from pydantic import BaseModel, ConfigDict, Field

from yishu.context import request_context


class TurnReply(BaseModel):
    """Final response only. The application owns all write receipts and cards."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body: str = Field(min_length=1, max_length=800, description="回应内容，不含保存回执或可选追问")
    question: str | None = Field(max_length=160, description="没有问题时填 null")
    purpose: Literal["none", "optional", "clarify", "consent", "safety"]

    def render(self) -> str:
        # Optional questions never replace the body. Preserve clarifications and safety questions.
        if self.question and self.purpose in {"clarify", "consent", "safety"}:
            return self.body + "\n" + self.question
        return self.body


class _JsonMode(ProviderStrategy):
    """DeepSeek JSON mode uses the same LangChain validation as native JSON Schema."""

    def to_model_kwargs(self):
        return {"response_format": {"type": "json_object"}}


def reply_format() -> str:
    mode = os.getenv("AGENT_REPLY_FORMAT", "json_object")
    if mode not in {"text", "json_schema", "json_object"}:
        raise ValueError("AGENT_REPLY_FORMAT must be text, json_object or json_schema")
    return mode


@wrap_model_call
def structured_reply(request, handler):
    """Use provider output constraints before the final message reaches the checkpoint."""
    mode = reply_format()
    if mode == "text":
        return handler(request)
    strategy = {"json_schema": ProviderStrategy, "json_object": _JsonMode}[mode](TurnReply)
    instruction = (
        '需要工具时正常调用工具。最终只输出 JSON，例如 {"body":"听见了。","question":null,"purpose":"none"}。'
        "body 写回应正文，保存结果由应用展示。问题单独写入 question。purpose 仅限 none（无）、"
        "optional（日常追问）、clarify（必要澄清）、consent（授权确认）、safety（安全）。"
    )
    settings = dict(request.model_settings)
    if request.tool_choice is not None:
        settings["tool_choice"] = request.tool_choice
    try:
        response = handler(
            request.override(
                system_prompt=(request.system_prompt or "") + "\n\n" + instruction,
                response_format=strategy,
                model_settings=settings,
            )
        )
    except StructuredOutputValidationError as exc:
        # Never pass malformed JSON to the client or replay a write.
        msg = exc.ai_message
        msg.content = "这次回复格式异常，请查看聊天记录。"
        msg.response_metadata["reply_format"] = "invalid"
        return ModelResponse(result=[msg])
    if isinstance(response.structured_response, TurnReply):
        msg = response.result[-1]
        msg.content = response.structured_response.render()
        msg.response_metadata["reply_format"] = mode
        msg.response_metadata["question_purpose"] = response.structured_response.purpose
        return ModelResponse(result=[msg])
    return response


# Compatibility for unstructured endpoints only.
# Match statements about the assistant's action, not a user's quoted memory.
_CLAIM = re.compile(
    r"(?:^|[，,。！!；;：:\s])(?:这一?次|这条|这件事|这句话|这话|这段|这个画面|这笔|刚才那句|这句)?"
    r"(?:我(?:这边|也|都)?|系统)?(?:已经|已|刚刚|刚|都|也|先|这次)?(?:帮你|替你|给你)?(?:把[^，,。！？\n]{1,40}?)?"
    r"(?:没有|没能|未能|没|未|暂时没|暂时无法|无法|不能|还没)?"
    r"(?:记(?:好|下|住|上|到|了|过)|存(?:好|下|上|了|进)|保存(?:好|下|了|成功|失败|到|(?=[。！!，,\s]|$))|"
    r"记录(?:好|下|了|成功)|写入(?:了|成功|失败)|收好了)(?!来的|的|那|事本|忆)"
)
# A partial token must not announce a result which might be contradicted later.
PREVIEW_HOLD = re.compile(r"记|存|写|收|回执")
_REQUEST = re.compile(r"(?:帮我|替我|请你?|给我)(?:把.{0,60})?(?:记一下|记住|记下|保存|存下|记录)")
_REQUIRED = re.compile(
    r"确认|同意|授权|允许|要我|要不要(?:我|帮|记|存|删|改)|可以(?:记|存|删|改)|方便(?:说|告诉)|"
    r"具体哪|哪一(?:条|个|份)|哪条|需要我|安全吗|危险|伤害|伤到|急救|轻生|自杀|活下去|身边有人|联系.{0,4}人"
)
_QUESTION = re.compile(
    r"[？?]|吗[，。！]|是不是|有没有|还记得.{0,20}吗|什么样[。！]?$|哪一(?:年|天)[。！]?$|多大了[。！]?$"
)
_CLOSING = re.compile(r"[^。！!？?\n]+[。！？?!]*$")
_SHARING = re.compile(r"今天|昨天|刚才|最近|小时候|我爸|我妈|路过|翻到|我把|想起")


def receipt(data: dict) -> str:
    if data.get("success") is not True:
        return "rejected" if data.get("status") == "rejected" else "unknown"
    if data.get("duplicate") or data.get("status") == "idempotent":
        return "duplicate"
    # Older tool messages carried memory_id instead of a status.
    if data.get("status") == "ok" or ("status" not in data and data.get("memory_id")):
        return "saved"
    return "unknown"


def _trim_followup(query: str, text: str, saved: bool) -> str:
    """Only remove optional closing questions after a complete response."""
    ctx = request_context.get()
    brief = ctx.get("brief_id") if ctx else None
    if brief in {"health", "decision"} or (brief and brief != "sharing" and not saved):
        return text
    if not brief and not saved and not _SHARING.search(query):
        return text
    if re.search(r"[?？]|问我|提问|采访|自杀|轻生|不想活|受伤|危险|医院|药|疼|血压|记错", query):
        return text
    match = _CLOSING.search(text)
    if not match or not _QUESTION.search(match[0]) or _REQUIRED.search(match[0]):
        return text
    if any(mark in match[0] for mark in "「」“”"):
        return text
    previous = text[: match.start()].rstrip()
    if previous and (not previous.endswith(("？", "?", "：", ":")) or _REQUIRED.search(previous)):
        return previous
    # “捡到一枚星星徽章——是在路边吗？” has an independent first clause.
    start, dash, _ = match[0].partition("——")
    if dash and len(start) >= 5 and not _QUESTION.search(start):
        return start.rstrip("，,") + "。"
    # No stand-alone statement remains. Let the caller rewrite the question.
    return ""


def delivered_text(query: str, reply: str, receipts: list[str], *, metadata: dict | None = None) -> str:
    """Keep substantive prose. Resolve uncertain, failed and mixed writes explicitly."""
    if not reply.strip():
        return reply
    outcomes = set(receipts)

    meta = metadata or {}
    if meta.get("reply_format"):
        # A valid JSON body can still contain a fabricated receipt. Reuse the
        # existing detector for a veto, without rewriting or splitting the body.
        claim = _CLAIM.search(reply)
        if outcomes & {"unknown", "rejected"} or outcomes == {"duplicate"} or claim:
            if claim and outcomes == {"saved"}:
                notice = "这条记忆可以在下方的卡片里查看。"
            else:
                notice = _write_notice(outcomes or {"unknown"})
            if meta.get("question_purpose") == "safety":
                safety = reply.rsplit("\n", 1)[-1] if claim else reply
                return safety + "\n" + notice
            return notice
        return reply

    # Preserve quoted speech and previous memories. Drop only receipt clauses.
    parts = re.split(r"(?<=[，,。！!；;？?\n])|(?<=——)", reply)
    kept = []
    for part in parts:
        if _CLAIM.search(part) and not re.search(r"[？?]|[「『“”」』]", part):
            continue
        kept.append(part)
    text = "".join(kept).strip()
    if outcomes & {"unknown", "rejected"} or outcomes == {"duplicate"}:
        notice = _write_notice(outcomes)
        # A write problem must not erase an urgent safety question or direction.
        urgent = [
            s for s in re.split(r"(?<=[。！？?!])", text) if re.search(r"安全吗|急救|120|110|伤害自己|身边有人", s)
        ]
        return "".join(urgent).strip() + notice
    if text != reply.strip():
        text = re.sub(r"(?:——|[，,])(?=\s*(?:$|\n))", "。", text)
        if not receipts and _REQUEST.search(query):
            return "这次没有收到保存确认，请稍后查看记忆列表。"
        if not text or text in {"好的，", "好的。", "好。", "嗯。"}:
            return "这条记忆可以在下方的卡片里查看。" if receipts else "我在听。"
    return _trim_followup(query, text, "saved" in outcomes)


def _write_notice(outcomes: set[str]) -> str:
    if "saved" in outcomes:
        return "只有部分内容确认保存了，其他内容还没有收到保存确认。"
    if "unknown" in outcomes:
        return "这次没收到保存确认，请稍后查看记忆列表。"
    if "rejected" in outcomes:
        return "这次没能写入记忆，请稍后再试。"
    return "记忆里已有这条内容，这次没有重复添加。"
