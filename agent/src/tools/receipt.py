"""回执渲染：**格式归代码，模型只负责把这一行原样附在回复末尾**。

为什么要有这个模块（2026-11-27 档1 §6）：
回执原本写在 system prompt 里（「严格遵守，不得增减字段」+ 7 个 emoji 字段），
于是人格片说「话不多、句子短」，规则却说「必须吐 7 行表单」——格式永远赢，
人设必然让位。把格式挪到代码后，prompt 只剩一句「原样附上 receipt」，
角色语域与结构化记录不再争同一个槽位。

设计约束：
  · 纯函数，无 IO、无依赖，可单测（不碰网络/DB/模型）。
  · 只做「有就写、没有就不写」，不补占位符——宁可少一段，也不编一个「无」。
  · 不出现 entry_id / collection_id / content_format：那些是内部字段，用户不需要。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

# 内容摘要上限：前 50 字（与原 prompt 的「内容前 50 字」一致）
CONTENT_PREVIEW_CHARS = 50
# 主题最多显示 2 个（保存时本就限定 1~2 个，这里再兜一层，防上游给多）
MAX_TOPICS = 2

MEMORY_SEP = "｜"


def _text(value: Any, limit: int = 0) -> str:
    """把任意值收成单行文本；limit>0 时按字符截断。"""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        parts = [_text(v) for v in value]
        text = "、".join(p for p in parts if p)
    else:
        text = str(value)
    text = " ".join(text.split()).strip()
    if limit and len(text) > limit:
        text = text[:limit]
    return text


def _topics(value: Any) -> str:
    if isinstance(value, str):
        # 上游可能传 JSON 字符串或顿号/逗号分隔
        raw = value.replace("，", ",").replace("、", ",").replace("[", "").replace("]", "")
        raw = raw.replace('"', "").replace("'", "")
        items: Iterable[Any] = [p for p in raw.split(",") if p.strip()]
    elif isinstance(value, (list, tuple, set)):
        items = value
    else:
        items = []
    names = [_text(v) for v in items]
    names = [n for n in names if n][:MAX_TOPICS]
    return "、".join(names)


def render_memory_receipt(
    *,
    content: Any,
    category: Any = None,
    mood: Any = None,
    topics: Any = None,
    people: Any = None,
    location: Any = None,
) -> str:
    """记忆保存回执：`已保存｜内容｜分类｜情绪｜主题` + 有则追加同行/地点。"""
    head = _text(content, CONTENT_PREVIEW_CHARS)
    parts = ["已保存", head, _text(category), _text(mood), _topics(topics)]
    # 固定五项（后三项可能为空，仍保留位置，避免下游按位置取值时错位）
    line = MEMORY_SEP.join(parts)
    if _text(people):
        line += f"{MEMORY_SEP}同行：{_text(people)}"
    if _text(location):
        line += f"{MEMORY_SEP}地点：{_text(location)}"
    return line


def render_collection_receipt(
    *,
    title: Any = None,
    content: Any = None,
    content_type: Any = None,
    topics: Any = None,
    mood: Any = None,
) -> str:
    """收藏回执：`已收藏｜标题｜类型｜主题` + 有情绪则追加。"""
    headline = _text(title) or _text(content, CONTENT_PREVIEW_CHARS)
    parts = ["已收藏", headline, _text(content_type), _topics(topics)]
    line = MEMORY_SEP.join(parts)
    if _text(mood):
        line += f"{MEMORY_SEP}情绪：{_text(mood)}"
    return line


__all__ = ["CONTENT_PREVIEW_CHARS", "render_collection_receipt", "render_memory_receipt"]
