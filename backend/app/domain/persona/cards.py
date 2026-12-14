"""Compatibility re-export of the v2 persona card contract.

契约真源在 ``app.domain.persona.service``（七卡 schema / 两个视图 / 整卡回落）。
本模块只提供语义化入口，避免调用方散落导入，也避免 service ↔ cards 循环 import。
"""

from app.domain.persona.service import (
    MAX_PERSONA_PROMPT_CHARS,
    PERSONA_CARD_VERSION,
    PERSONA_CARDS,
    PERSONA_CARDS_BY_ID,
    AuditPersonaMeta,
    PersonaCard,
    PromptPersonaView,
    resolve_persona_card,
    view_from_mapping,
)

__all__ = [
    "MAX_PERSONA_PROMPT_CHARS",
    "PERSONA_CARDS",
    "PERSONA_CARDS_BY_ID",
    "PERSONA_CARD_VERSION",
    "AuditPersonaMeta",
    "PersonaCard",
    "PromptPersonaView",
    "resolve_persona_card",
    "view_from_mapping",
]
