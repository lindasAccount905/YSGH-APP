"""prompt 身份指纹（P-06）的验收测试。

要防的三件事：

1. **两次算不一致** —— 指纹自己不稳定，就没法用它做 A/B 归因（"这两轮的
   manifest 不一样"到底是 prompt 变了还是算错了？）。
2. **sp 换了文件指纹不动** —— 灰度/热替换（`AGENT_PROMPT_FILE`）是这套系统**唯一**
   的 prompt 回滚通道（见 `test_prompt_hot_reload.py`）；如果指纹跟不上它，
   "这一轮是哪版 prompt"就又变成靠猜。
3. **字段名踩敏感词** —— `yishu.observability._reject_sensitive` 是**抛异常**而不是
   静默丢弃，字段名里带一个 `prompt` 就会让 `log_event` 炸掉、再被上层 except 吞掉，
   整条埋点静默失效（这个坑真踩过，故单独立一条测试钉死）。
"""

from __future__ import annotations

import os

from agents import prompt_manifest as pm

#: `/health` 与日志里必须出现的短指纹字段（都不含 "prompt" 子串）
FP_KEYS = ("sp_fp", "cards_fp", "skills_fp", "tools_fp", "manifest_fp")


def test_manifest_is_deterministic() -> None:
    """同一份输入算两次必须逐字段相同（含 manifest_fp）。"""
    first = pm.compute_manifest()
    second = pm.compute_manifest()
    assert first == second, "指纹不确定 ⇒ 无法用于 A/B 归因"

    for key in ("sp_sha1", "sp_chars", "cards_sha1", "skills_sha1", "tools_sha1", "model", "manifest_fp"):
        assert key in first, f"manifest 缺字段 {key}"
    assert first["sp_sha1"], "sp 指纹为空：说明基座 prompt 没读到"
    assert int(first["sp_chars"]) > 1000, "sp 字数异常（配置读错了？）"
    assert len(str(first["manifest_fp"])) == pm.FP_CHARS
    # 角色卡载体在仓库里是存在的；缺失说明路径算错了（打包/搬家后要能立刻发现）
    assert first["cards_sha1"], f"角色卡文件未找到：{pm.PERSONA_SERVICE}"


def test_cache_returns_equal_value_after_reset() -> None:
    """清缓存后重算必须与缓存值一致（缓存不能改变结果，只能改变耗时）。"""
    cached = pm.compute_manifest()
    pm.reset_manifest_cache()
    fresh = pm.compute_manifest()
    assert cached == fresh


def test_sp_file_override_changes_fingerprint(tmp_path, monkeypatch) -> None:
    """换成 `AGENT_PROMPT_FILE` 指的另一份 sp ⇒ sp 指纹与 manifest_fp 都必须变。"""
    baseline = pm.compute_manifest()

    path = tmp_path / "sp_v2.txt"
    path.write_text("版本 A：旧口径（这一行只为了与基座不同）", encoding="utf-8")
    monkeypatch.setenv("AGENT_PROMPT_FILE", str(path))
    # 与 test_prompt_hot_reload 同一手法：mtime 必须真的前进，不能靠 resolution 碰运气
    future = os.path.getmtime(path) + 10
    os.utime(path, (future, future))

    changed = pm.compute_manifest()
    assert changed["sp_sha1"] != baseline["sp_sha1"], "sp 来源换了，指纹没跟上"
    assert changed["sp_chars"] != baseline["sp_chars"]
    assert changed["manifest_fp"] != baseline["manifest_fp"], "合成指纹必须一起变"
    # 角色卡/技能/工具没动 ⇒ 这三项应当保持不变（变说明指纹掺了无关输入）
    assert changed["cards_sha1"] == baseline["cards_sha1"]
    assert changed["skills_sha1"] == baseline["skills_sha1"]
    assert changed["tools_sha1"] == baseline["tools_sha1"]


def test_short_fingerprints_are_log_safe() -> None:
    """`prompt_fingerprints()` 的字段名必须能直接进 `log_event`（不抛 SensitiveFieldError）。"""
    from yishu.observability import log_event

    fps = pm.prompt_fingerprints()
    assert set(fps) == set(FP_KEYS)
    for key, value in fps.items():
        assert "prompt" not in key, f"字段名 {key} 含敏感词 prompt，log_event 会抛异常"
        assert isinstance(value, str)
    assert len(fps["manifest_fp"]) == pm.FP_CHARS

    # 真打一条（敏感词是抛异常，不是静默丢弃 ⇒ 能走到这里就说明字段名合规）
    log_event("test_prompt_manifest_fields", **fps)


def test_runtime_summary_carries_fingerprints() -> None:
    """/health 与启动日志都读 `agent_runtime_summary()` ⇒ 字段必须在这里出现。"""
    from agents import agent as agent_mod
    from yishu.observability import log_event

    summary = agent_mod.agent_runtime_summary()
    for key in FP_KEYS:
        assert key in summary, f"agent_runtime_summary 缺 {key}"
        assert isinstance(summary[key], str)
    assert len(summary["manifest_fp"]) == pm.FP_CHARS
    assert summary["sp_fp"] == pm.compute_manifest()["sp_sha1"][: pm.FP_CHARS]

    # 摘要会被摊平进 startup_config 日志（chat_service._agent_summary_fields），
    # 这里直接按"摊平后的键名"打一条，确保前缀 agent_ 之后仍不触雷。
    flattened = {f"agent_{k}": summary[k] for k in FP_KEYS if k in summary}
    log_event("test_runtime_summary_fields", **flattened)


def test_safe_fingerprints_never_raises(monkeypatch) -> None:
    """指纹算不出来时，探活接口必须继续可用（空串），而不是 500。"""

    def _boom(*_args, **_kwargs):
        raise RuntimeError("模拟：读文件炸了")

    monkeypatch.setattr(pm, "compute_manifest", _boom)
    fps = pm.safe_fingerprints()
    assert set(fps) == set(FP_KEYS)
    assert all(value == "" for value in fps.values())
