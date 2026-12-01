"""指标必须由**真实链路**写进去，不是只在测试里手工调一次。

2026-12-02：`observe_prompt_clip` 一度没有任何调用点（"指标写了但永远为 0"）。
这里从装配器走一遍真实的裁剪路径，确认计数会动。
"""
from __future__ import annotations

from agents import metrics
from agents.prompt_layers import PromptAssembler


def test_prompt_clip_is_counted_from_real_assembly():
    metrics.reset()
    assembler = PromptAssembler()
    assembler.assemble(
        "基础人格",
        tool_registry={
            "extra_tools": [
                {"name": f"tool_{i}", "description": "很长的工具说明" * 20} for i in range(10)
            ]
        },
    )
    snap = metrics.snapshot()
    assert snap["prompt_clips"] >= 1
    assert snap["prompt_clip_chars"] > 0
    assert snap["distributions"]["prompt_clip_block"].get("tool_registry", 0) >= 1
