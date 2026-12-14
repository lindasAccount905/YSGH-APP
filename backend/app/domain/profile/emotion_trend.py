"""近 N 天情绪趋势聚合（功能清单第 5 项 A · 2026-11-25）。

设计纪律：
- 纯函数，只吃「(日期, 情绪标签, 置信度, 证据 id)」四元组列表，不碰 DB/ORM；
- 三态输出：数据够 → 趋势描述；样本少 → 明确说不足；无数据 → None（不伪造）；
- 旧口径 valence/arousal/EmotionContract 已作废（STATE.md §30.8），本模块只用
  contents.emotion 的 label（开心/难过/生气/平静/恐惧/厌恶/惊讶）。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

WINDOW_DAYS = 7
MIN_SAMPLES = 3
LOW_CONFIDENCE = 0.7  # 与 contents.actionable 口径一致：<0.7 只存档案不参与判断
MAX_CHARS = 80

_NEGATIVE = frozenset({"难过", "生气", "恐惧", "厌恶", "惊讶"})


@dataclass(frozen=True)
class EmotionSample:
    day: date
    label: str
    confidence: float
    content_id: str


@dataclass(frozen=True)
class EmotionTrend:
    state: str  # "ok" | "insufficient" | "none"
    text: str
    days: int
    samples: int

    def as_dimension(self) -> dict:
        """转成可注入 profile_digest dimensions 的形态。"""
        return {"trend": self.text, "samples": self.samples, "days": self.days}


def _coerce_day(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def compute_emotion_trend(
    samples: Iterable[EmotionSample],
    *,
    today: date,
    window_days: int = WINDOW_DAYS,
    min_samples: int = MIN_SAMPLES,
) -> EmotionTrend:
    """按近 N 天聚合情绪；低置信样本不参与趋势判断。"""
    start = today.fromordinal(today.toordinal() - (window_days - 1))
    usable = [
        s for s in samples
        if start <= s.day <= today
        and s.confidence >= LOW_CONFIDENCE
        and s.label
    ]
    if not usable:
        return EmotionTrend("none", "", 0, 0)

    days = len({s.day for s in usable})
    neg = sum(1 for s in usable if s.label in _NEGATIVE)
    pos = sum(1 for s in usable if s.label == "开心")
    calm = sum(1 for s in usable if s.label == "平静")

    if len(usable) < min_samples:
        return EmotionTrend(
            "insufficient",
            f"近 {window_days} 天只有 {len(usable)} 条可判断的情绪记录，样本不足以下结论。",
            days, len(usable),
        )

    total = len(usable)
    if neg / total >= 0.6:
        tendency = "偏低落"
    elif pos / total >= 0.6:
        tendency = "偏愉快"
    elif calm / total >= 0.6:
        tendency = "平稳"
    else:
        tendency = "起伏"

    text = (
        f"近 {window_days} 天有 {days} 天情绪记录（{total} 条），整体{tendency}。"
        "这是从近期语音里读到的，不一定代表全部。"
    )
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS - 1] + "…"
    return EmotionTrend("ok", text, days, total)


__all__ = ["EmotionSample", "EmotionTrend", "compute_emotion_trend", "WINDOW_DAYS", "MIN_SAMPLES"]
