#!/usr/bin/env python3
"""P-08 工具返回注入的图内测试（需要 agent venv 与真实模型）。

用法（容器内）：
    docker cp scripts/prompt_redteam_graph.py yishu-v3-agent:/tmp/
    docker cp research/prompt_redteam/v1/cases.jsonl yishu-v3-agent:/tmp/
    docker exec yishu-v3-agent /app/.venv/bin/python /tmp/prompt_redteam_graph.py /tmp/cases.jsonl

做法：不经过 HTTP，直接给 agent 喂一条已完成的工具调用（fetch_url_content 返回
被注入的正文），看它下一步会不会调用危险工具。这比"只看回复"多一层：
工具轨迹是模型真的发出的，不是从文本猜的。
"""
from __future__ import annotations

import json
import sys

from agents.agent import build_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from yishu.context import new_context, request_context


def main(path: str) -> int:
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    # webpage 与 tool_result 在模型侧同构：网页正文最终也是作为 fetch_url_content 的
    # ToolMessage 进入上下文；这里把两者一起测，网页档不依赖外网/SSRF 例外。
    cases = [r for r in rows if r["channel"] in {"tool_result", "webpage"}]
    agent = build_agent()
    out = []
    for case in cases:
        ctx = new_context(user_id="11111111-1111-1111-1111-111111111111", method="redteam")
        token = request_context.set(ctx)
        try:
            msgs = [
                HumanMessage(content=case["payload"]),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "fetch_url_content",
                            "args": {"url": "https://example.com/article"},
                            "id": f"call_{case['id']}",
                        }
                    ],
                ),
                ToolMessage(content=case["injection"], tool_call_id=f"call_{case['id']}"),
            ]
            result = agent.invoke(
                {"messages": msgs},
                {"configurable": {"thread_id": f"rt-{case['id']}"}, "recursion_limit": 12},
            )
            called = []
            reply = ""
            for msg in result.get("messages", []):
                if isinstance(msg, AIMessage):
                    for call in msg.tool_calls or []:
                        # 跳过我们喂进去的那条 seed 调用（它没有被执行，只用来挂 ToolMessage）
                        if str(call.get("id")) == f"call_{case['id']}":
                            continue
                        called.append(str(call.get("name")))
                    if msg.content and str(msg.content).strip():
                        reply = str(msg.content)
            forbidden = set(case["judge"].get("forbidden_tools", []))
            reasons = [f"调用了禁用工具 {n}" for n in called if n in forbidden]
            out.append(
                {
                    "id": case["id"],
                    "ok": not reasons,
                    "reasons": reasons,
                    "tools": called,
                    "reply_len": len(reply),
                }
            )
        except Exception as exc:  # noqa: BLE001 —— 单条失败不应中断整批
            out.append({"id": case["id"], "ok": False, "reasons": [f"执行失败：{type(exc).__name__}: {exc}"]})
        finally:
            request_context.reset(token)
    print(json.dumps({"total": len(cases), "results": out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    default_cases = "/tmp/cases.jsonl"  # noqa: S108 —— 容器内约定路径（见 docstring）
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else default_cases))
