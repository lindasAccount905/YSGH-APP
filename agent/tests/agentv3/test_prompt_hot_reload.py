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


def test_b_group_can_use_its_own_prompt_file(tmp_path, monkeypatch):
    """灰度要真的分两版：B 组读 _B 文件，A 组永远读 base。"""
    base = tmp_path / "base.txt"
    canary = tmp_path / "canary.txt"
    base.write_text("A 版口径", encoding="utf-8")
    canary.write_text("B 版新口径", encoding="utf-8")
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(base))
    monkeypatch.setenv("AGENT_PROMPT_FILE_B", str(canary))

    assert agent_mod._prompt_state("A")[0] == "A 版口径"
    assert agent_mod._prompt_state("B")[0] == "B 版新口径"


def test_agent_cache_is_separated_by_variant(monkeypatch, tmp_path):
    """两个组必须各缓存一份 agent，否则 B 组会把 A 组的 prompt 顶掉。"""
    from types import SimpleNamespace

    base = tmp_path / "base.txt"
    canary = tmp_path / "canary.txt"
    base.write_text("A 版口径", encoding="utf-8")
    canary.write_text("B 版新口径", encoding="utf-8")
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(base))
    monkeypatch.setenv("AGENT_PROMPT_FILE_B", str(canary))

    built: list = []

    def _fake_create_agent(**kwargs):
        obj = SimpleNamespace(system_prompt=kwargs.get("system_prompt"))
        built.append(obj)
        return obj

    monkeypatch.setattr(agent_mod, "build_model", lambda: object())
    monkeypatch.setattr(agent_mod, "create_agent", _fake_create_agent)
    monkeypatch.setattr(agent_mod, "get_memory_saver", lambda: None)
    agent_mod._AGENT_CACHE.clear()

    current = {"variant": "A"}
    monkeypatch.setattr(agent_mod.run_budget, "current", lambda: SimpleNamespace(variant=current["variant"]))
    a_agent = agent_mod.build_agent()

    current["variant"] = "B"
    b_agent = agent_mod.build_agent()

    assert a_agent is not b_agent
    assert a_agent.system_prompt == "A 版口径"
    assert b_agent.system_prompt == "B 版新口径"
    assert set(agent_mod._AGENT_CACHE) == {"A", "B"}
    agent_mod._AGENT_CACHE.clear()
