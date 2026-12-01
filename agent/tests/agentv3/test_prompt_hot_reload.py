"""prompt 也要能"改文件即生效、删文件即回滚"（H-10 的 prompt 内容域）。

路径在部署时固定（AGENT_PROMPT_FILE），之后只改文件内容；按 mtime 失效，
下一次请求就重建 agent。不设这个变量时行为与原来逐字一致。
"""
from __future__ import annotations

import os

from agents import agent as agent_mod


def test_prompt_file_overrides_config_and_reloads(tmp_path, monkeypatch):
    path = tmp_path / "sp.txt"
    path.write_text("版本 A：旧口径", encoding="utf-8")
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(path))

    text, key, source = agent_mod._prompt_state()
    assert text == "版本 A：旧口径"
    assert source.startswith("file:")
    old_key = key

    path.write_text("版本 B：新口径", encoding="utf-8")
    future = os.path.getmtime(path) + 10
    os.utime(path, (future, future))

    text2, key2, _ = agent_mod._prompt_state()
    assert text2 == "版本 B：新口径"
    assert key2 != old_key, "文件变了缓存键必须变，否则会一直用旧 prompt"


def test_empty_or_missing_file_falls_back_to_config(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(tmp_path / "nope.txt"))
    text, _, source = agent_mod._prompt_state()
    assert source == "config"
    assert text  # 回落 JSON 里的 sp，不是空串
