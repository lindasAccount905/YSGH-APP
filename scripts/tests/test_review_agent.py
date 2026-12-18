# ruff: noqa: S101, PLW0108 —— 本文件就是 pytest 测试，断言与测试夹具属于本职
"""门禁自身的可信度测试（「裁判要被审判」）。

原则：不依赖真库状态——所有 git 输出、文件树、报告路径都通过 monkeypatch
指向临时目录。每条断言对应一类**不能被放宽**的门禁语义。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_harness  # noqa: E402
import review_agent  # noqa: E402
from gate_exit import ENV_ERR_PREFIX  # noqa: E402


@pytest.fixture
def fake_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把门禁的 ROOT 与 cwd 同时切到临时目录（check_* 两种路径解析都要覆盖）。"""
    monkeypatch.setattr(review_agent, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


# ─── 1. 三套扫描口径（同一张配置表，语义不混） ─────────────────────────────


def test_scope_files_full_axes_keep_their_distinct_semantics(monkeypatch, fake_repo):
    """syntax 排除 client/；lint 排除 agent/archive/角色卡仓；secrets **保留 client/**。"""
    candidates = [
        "backend/app/a.py",
        "client/main.py",
        "client/utils/config.uts",
        "agent/legacy.py",
        "archive/old.py",
        "research/character-cards/foreverse-character-card-skills/card.py",
        "docs/harness/tools/_gen.py",
        ".cowork-temp/scratch.py",
        "agent/vendor/linger-upstream/lib.test.ts",
    ]
    monkeypatch.setattr(review_agent, "_repo_text_candidates", lambda: candidates)
    monkeypatch.setattr(
        review_agent,
        "run",
        lambda cmd, **kwargs: (0, "\n".join(p for p in candidates if p.endswith(".py"))),
    )
    monkeypatch.setattr(review_agent, "_dirty_files", lambda: set())

    syntax, lint, secrets = review_agent._scope_files(full=True)

    assert "backend/app/a.py" in syntax
    assert "client/main.py" not in syntax  # Python 工具链不扫客户端
    assert "agent/legacy.py" in syntax  # 语法仍覆盖 agent（只是 lint 豁免）
    assert "backend/app/a.py" in lint
    assert "agent/legacy.py" not in lint
    assert "archive/old.py" not in lint
    assert "research/character-cards/foreverse-character-card-skills/card.py" not in lint
    assert "docs/harness/tools/_gen.py" not in lint
    assert "client/utils/config.uts" in secrets  # D14-25 修过的假绿，不能回退
    assert "agent/vendor/linger-upstream/lib.test.ts" in secrets  # 由 check_secrets 可见地排除


def test_fast_scope_reads_real_index_even_with_unstaged_edits(monkeypatch, fake_repo):
    """Exercise git itself: a misplaced --cached must not silently select the working tree."""
    run = review_agent.run
    monkeypatch.setattr(review_agent, "run", lambda args: run(args, cwd=fake_repo))
    assert review_agent.run(["git", "init", "-q"])[0] == 0
    staged = fake_repo / "称谓.py"
    dirty = fake_repo / "other.py"
    staged.write_text("value = 1\n", encoding="utf-8")
    dirty.write_text("value = 2\n", encoding="utf-8")
    assert review_agent.run(["git", "add", "--", staged.name, dirty.name])[0] == 0
    dirty.write_text("value = 3\n", encoding="utf-8")
    syntax, lint, secrets = review_agent._scope_files(full=False)
    assert set(syntax) == set(secrets) == {staged.name, dirty.name}
    assert lint == [staged.name]


def test_scope_files_fast_only_staged_and_lint_skips_dirty(monkeypatch, fake_repo):
    """快模式仍只扫本次提交文件；有未暂存改动的文件只跳过 lint。"""
    staged = ["backend/app/a.py", "dirty.py", "client/x.uts", "agent/vendor/v.ts"]
    monkeypatch.setattr(review_agent, "_staged_files", lambda: staged)
    monkeypatch.setattr(review_agent, "_dirty_files", lambda: {"dirty.py"})

    syntax, lint, secrets = review_agent._scope_files(full=False)

    assert syntax == ["backend/app/a.py", "dirty.py"]
    assert lint == ["backend/app/a.py"]
    assert secrets == staged  # 过滤留给 check_secrets，以便统计 vendor 排除数


def test_axis_config_is_single_source():
    """三套口径必须由同一张表描述；各轴关键差异逐条钉死。"""
    axes = review_agent.SCAN_SCOPES
    assert axes["syntax"].allows("client/main.py") is False
    assert axes["syntax"].allows("agent/legacy.py") is True
    assert axes["secrets"].allows("client/utils/config.uts") is True
    assert axes["secrets"].allows("agent/vendor/linger-upstream/lib.test.ts") is False
    assert axes["todos"].allows("client/main.py") is False
    assert axes["lint"].allows("agent/legacy.py") is False
    assert axes["lint"].allows("backend/app/a.py") is True


# ─── 2. 退出码分流（环境错误 vs 真违规） ────────────────────────────────────


def test_classify_failure_splits_env_and_real():
    blocking = {
        "tests": (False, f"{ENV_ERR_PREFIX} pytest 进程被信号终止"),
        "lint": (False, "E501 line too long"),
    }
    env, real = review_agent._classify_failure(blocking)
    assert env == ["tests"]
    assert real == ["lint"]

    env, real = review_agent._classify_failure({"secrets": (False, "疑似密钥")})
    assert env == []
    assert real == ["secrets"]


def test_test_failure_classifier_never_downgrades_assertion():
    """真 AssertionError 即使与 Redis/Qdrant 报错同场，也必须判为真违规。"""
    output = """
    ____ backend/tests/test_a.py::test_assert ____
    def test_assert():
        assert actual == expected
    E   AssertionError: assert 1 == 2
    ____ backend/tests/test_b.py::test_redis ____
    E   redis.exceptions.ConnectionError: Error 111 connecting to 127.0.0.1:6379
    """
    failed = ["FAILED backend/tests/test_a.py::test_assert", "ERROR backend/tests/test_b.py::test_redis"]
    real, env = review_agent._classify_test_failures(output, failed)
    assert any("test_assert" in x for x in real)
    assert any("test_redis" in x for x in env)
    assert not any("test_assert" in x for x in env)


def test_run_tests_returns_structured_result(monkeypatch, fake_repo):
    """run_tests 不再只回一段 stdout：真违规/环境阻塞必须分开落到结构化字段。"""
    output = (
        "____ test_x ____\nE   AssertionError: assert 1 == 2\n"
        "____ test_y ____\nE   redis.exceptions.ConnectionError: 127.0.0.1:6379\n"
    )
    monkeypatch.setattr(review_agent, "run", lambda cmd, **kwargs: (1, output))
    monkeypatch.setattr(review_agent, "_failed_tests_from_report", lambda: ["test_x", "test_y"])
    # run_tests 现在优先读 test_agent 落盘的完整 pytest 输出；测试须 stub 该证据源，
    # 否则会读到夹具目录里的旧文件（与本用例构造的 traceback 无关）。
    monkeypatch.setattr(review_agent, "_pytest_detail_output", lambda: output)

    result = review_agent.run_tests()

    assert set(result) == {"ok", "real_failures", "env_blocked", "raw_tail"}
    assert result["ok"] is False
    assert result["real_failures"] == ["test_x"]
    assert result["env_blocked"] == ["test_y"]


def test_test_result_to_check_keeps_three_state_semantics():
    env_check = review_agent._test_result_to_check({
        "ok": False, "real_failures": [], "env_blocked": ["redis 6379"], "raw_tail": "tail",
    })
    assert env_check[0] is False and env_check[1].startswith(ENV_ERR_PREFIX)
    real_check = review_agent._test_result_to_check({
        "ok": False, "real_failures": ["AssertionError"], "env_blocked": ["redis 6379"], "raw_tail": "tail",
    })
    assert real_check[0] is False and not real_check[1].startswith(ENV_ERR_PREFIX)


def test_check_lint_skips_tracked_but_deleted_file(monkeypatch, fake_repo):
    """tracked 但已删的文件交给 ruff 会产生 E902 假红，必须与 syntax 同口径跳过。"""
    (fake_repo / "live.py").write_text("x = 1\n", encoding="utf-8")
    seen: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        seen.append(list(cmd))
        return 0, "All checks passed!"

    monkeypatch.setattr(review_agent, "run", fake_run)
    ok, msg = review_agent.check_lint(["live.py", "deleted_still_tracked.py"])

    assert ok is True and "All checks passed!" in msg
    assert seen and "deleted_still_tracked.py" not in seen[0]


# ─── 3. secrets 的 vendor 排除可见、且不放宽 client ────────────────────────


def test_check_secrets_excludes_vendor_visibly_but_still_catches_client(fake_repo):
    fake_key = "sk-" + "A" * 24  # noqa: S105 —— 合成测试密钥，不是真实凭证
    vendor = fake_repo / "agent/vendor/linger-upstream/lib.test.ts"
    client = fake_repo / "client/utils/config.uts"
    vendor.parent.mkdir(parents=True)
    client.parent.mkdir(parents=True)
    vendor.write_text(f"const key = '{fake_key}'\n", encoding="utf-8")
    client.write_text(f"const key = '{fake_key}'\n", encoding="utf-8")

    ok, msg = review_agent.check_secrets([
        "agent/vendor/linger-upstream/lib.test.ts", "client/utils/config.uts",
    ])

    assert ok is False
    assert "client/utils/config.uts:1" in msg
    assert "lib.test.ts" not in msg
    assert "vendor" in msg and "1" in msg  # 排除数必须可见，不能静默
    assert review_agent.SECRET_SCAN_STATS["vendor_excluded"] == 1


# ─── 4. syntax 跳过已删除文件，但不吞真语法错误 ──────────────────────────────


def test_check_syntax_skips_deleted_and_still_catches_bad_file(fake_repo):
    good = fake_repo / "good.py"
    bad = fake_repo / "bad.py"
    good.write_text("x = 1\n", encoding="utf-8")
    bad.write_text("def broken(:\n", encoding="utf-8")

    ok, msg = review_agent.check_syntax(["good.py", "deleted_still_tracked.py", "bad.py"])

    assert ok is False
    assert "bad.py" in msg
    assert "deleted_still_tracked.py" not in msg
    assert "1 files compiled OK" not in msg  # 删除文件不计入「已编译通过」


# ─── 5. baseline 幽灵条目：降级 WARN + 只收缩的自动修复 ─────────────────────


def test_structure_ghost_entry_warns_but_never_blocks(monkeypatch):
    ghost = audit_harness.BaselineStale(
        "dup_patterns.soft_delete_filter.per_file", "backend/app/services/rag/recall.py", 2,
    )
    monkeypatch.setattr(audit_harness, "baseline_stale_entries", lambda: [ghost])

    monkeypatch.setattr(audit_harness, "structure_findings", lambda: ["真新增违规"])
    ok, msg = review_agent.check_structure()
    assert ok is False and "真新增违规" in msg and "WARN" in msg

    monkeypatch.setattr(audit_harness, "structure_findings", lambda: [])
    ok, msg = review_agent.check_structure()
    assert ok is True and "WARN" in msg and "recall.py" in msg


def test_fix_baseline_only_removes_ghosts_and_shrinks_totals(tmp_path, monkeypatch):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({
        "dup_patterns": {
            "soft_delete_filter": {
                "total": 5,
                "per_file": {"live.py": 2, "ghost.py": 3},
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(audit_harness, "BASELINE_PATH", baseline)
    monkeypatch.setattr(audit_harness, "baseline_stale_entries", lambda: [
        audit_harness.BaselineStale("dup_patterns.soft_delete_filter.per_file", "ghost.py", 3),
    ])

    removed = audit_harness.fix_baseline()
    data = json.loads(baseline.read_text(encoding="utf-8"))
    entry = data["dup_patterns"]["soft_delete_filter"]

    assert removed == 1
    assert "ghost.py" not in entry["per_file"]
    assert entry["per_file"] == {"live.py": 2}
    assert entry["total"] == 2  # 收缩而非放宽；真新增违规仍会超过这条线


# ─── 6. `_imports_module` 的 AST 缓存（语义不变、避免重复解析） ─────────────


def _load_boundary_module() -> object:
    path = Path(__file__).resolve().parents[2] / "backend" / "tests" / "test_import_boundary.py"
    spec = importlib.util.spec_from_file_location("boundary_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_imports_module_caches_parse_and_invalidates_on_change(tmp_path, monkeypatch):
    boundary = _load_boundary_module()
    source = tmp_path / "sample.py"
    source.write_text("from app.services.echo import call\n", encoding="utf-8")

    calls: list[str] = []
    real_parse = ast.parse

    def counting_parse(text, *args, **kwargs):
        calls.append(str(text))
        return real_parse(text, *args, **kwargs)

    monkeypatch.setattr(boundary.ast, "parse", counting_parse)
    monkeypatch.setattr(boundary, "_PARSE_CACHE", {})

    assert boundary._imports_module(source, "app.services.echo") is True
    assert boundary._imports_module(source, "app.services.consent") is False
    assert len(calls) == 1  # 同一文件两个端口查询，只解析一次

    source.write_text("from app.services.consent import call\n", encoding="utf-8")
    stamp = source.stat().st_mtime_ns + 1_000_000_000
    os.utime(source, ns=(stamp, stamp))

    assert boundary._imports_module(source, "app.services.consent") is True
    assert len(calls) == 2  # 文件变了必须重新解析，否则缓存会掩盖真违规


# ─── 反假绿硬断言（2026-11-25，功能清单第 27 项）───────────────────────


def test_mode_distinguishes_static_from_full():
    """--skip-tests 的全量扫描必须标 full-static，不冒充 full。"""
    assert review_agent.compute_mode(True, False) == "full"
    assert review_agent.compute_mode(True, True) == "full-static"
    assert review_agent.compute_mode(False, False) == "fast"


def test_full_without_test_axis_is_blocked():
    """负向探针：full 模式 + test_result=None 必须被判红。"""
    reason = review_agent.full_without_test_axis_error("full", None)
    assert reason and "test_result=None" in reason


def test_static_mode_and_fast_mode_are_not_blocked():
    """full-static / fast 不带测试轴是合法的，不误判。"""
    assert review_agent.full_without_test_axis_error("full-static", None) == ""
    assert review_agent.full_without_test_axis_error("fast", None) == ""
    assert review_agent.full_without_test_axis_error("full", {"ok": True}) == ""
