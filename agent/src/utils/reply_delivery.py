"""Use this turn's write receipts for both the message and its cards."""

from __future__ import annotations

import re

from yishu.context import request_context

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


def delivered_text(query: str, reply: str, receipts: list[str]) -> str:
    """Keep substantive prose. Resolve uncertain, failed and mixed writes explicitly."""
    if not reply.strip():
        return reply
    outcomes = set(receipts)

    # Preserve quoted speech and previous memories. Drop only receipt clauses.
    parts = re.split(r"(?<=[，,。！!；;？?\n])|(?<=——)", reply)
    kept = []
    for part in parts:
        if _CLAIM.search(part) and not re.search(r"[？?]|[「『“”」』]", part):
            continue
        kept.append(part)
    text = "".join(kept).strip()
    if outcomes & {"unknown", "rejected"} or outcomes == {"duplicate"}:
        if "saved" in outcomes:
            notice = "只有部分内容确认保存了，其他内容还没有收到保存确认。"
        elif "unknown" in outcomes:
            notice = "这次没收到保存确认，请稍后查看记忆列表。"
        elif "rejected" in outcomes:
            notice = "这次没能写入记忆，请稍后再试。"
        else:
            notice = "记忆里已有这条内容，这次没有重复添加。"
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
