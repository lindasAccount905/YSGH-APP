"""prompt 门禁（P-07）的契约测试。

门禁自己也要有测试，理由和门禁本身一样：**"跑了但没判"比没跑更危险**。
这里钉死四件事：

1. 干净的树必须是绿的 —— 否则门禁会被 `--no-verify` 绕过，等于没有；
2. 基线被改一个哈希必须红 —— 否则"改基线"就能洗掉一切 sp 改动；
3. `--update` 之后必须恢复绿 —— 否则有意改动的人无从过关，只能绕过门禁；
4. lint 告警**不改变退出码** —— 任务书明确要求 lint 只告警；一旦它阻断，
   就会逼人为了让数字好看去改文字（P-03 的口径本来就被证明是统计造出来的）。

不依赖网络 / 模型 / 数据库，纯标准库 + 文件系统。
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
GATE_PATH = REPO_ROOT / "scripts" / "prompt_gate.py"
REAL_BASELINE = REPO_ROOT / "docs" / "prompt" / "prompt_baseline.json"


def _load_gate():
    """按文件路径加载 `scripts/prompt_gate.py`（不依赖 sys.path / 是否打包成模块）。"""
    if not GATE_PATH.is_file():
        pytest.skip(f"prompt 门禁脚本不存在：{GATE_PATH}")
    spec = importlib.util.spec_from_file_location("prompt_gate_under_test", GATE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gate = _load_gate()


def _make_repo(tmp: Path) -> Path:
    """搭一个最小仓库骨架：两个显式追踪文件 + 一组 glob 追踪文件。

    刻意不复制真仓库（角色卡 service.py 有 27KB、技能 7 篇）——门禁只做字节哈希，
    内容是什么不影响判定；用最小骨架才能让"改一个字符 ⇒ 变红"这条断言读得懂。
    """
    (tmp / "agent" / "config" / "prompts").mkdir(parents=True)
    (tmp / "agent" / "src" / "skills" / "demo").mkdir(parents=True)
    (tmp / "agent" / "src" / "tools").mkdir(parents=True)
    (tmp / "backend" / "app" / "domain" / "persona").mkdir(parents=True)

    sp = "这是演示用 sp。\n不要泛泛安慰，先复述他刚说的那件具体的事。\n"
    (tmp / "agent" / "config" / "agent_llm_config.json").write_text(
        json.dumps({"sp": sp}, ensure_ascii=False), encoding="utf-8"
    )
    (tmp / "backend" / "app" / "domain" / "persona" / "service.py").write_text(
        "ROLE_CARD_OPTIONS = {'warm': '温和'}\n", encoding="utf-8"
    )
    (tmp / "agent" / "config" / "prompts" / "demo.md").write_text("# 演示稿\n", encoding="utf-8")
    (tmp / "agent" / "src" / "skills" / "demo" / "SKILL.md").write_text("# 技能\n", encoding="utf-8")
    (tmp / "agent" / "src" / "tools" / "demo_tools.py").write_text(
        'def demo():\n    """演示工具。"""\n', encoding="utf-8"
    )
    return tmp


# ── 1. 干净树必须绿 ─────────────────────────────────────────────────────────


def test_clean_tree_passes(capsys) -> None:
    """真实仓库的干净树：`--check` 退出 0，且确实追到了文件（不是空跑即绿）。"""
    report = gate.check(root=REPO_ROOT)
    capsys.readouterr()
    assert report["ok"] is True, gate.format_report(report)
    assert report["changed"] == [] and report["missing"] == [] and report["added"] == []
    assert report["tracked"] >= 10, f"追踪文件只有 {report['tracked']} 个，枚举逻辑可疑"
    assert report["lint"]["sp_chars"] > 1000, "sp 正文没读到，lint 是空跑"

    assert gate.main(["--check", "--root", str(REPO_ROOT)]) == 0
    capsys.readouterr()


def test_missing_baseline_is_red(tmp_path, capsys) -> None:
    """基线不存在 ⇒ 红（否则删掉基线就能免检）。"""
    repo = _make_repo(tmp_path / "repo")
    report = gate.check(root=repo)
    capsys.readouterr()
    assert report["ok"] is False
    assert gate.exit_code(report) == 1
    assert "--update" in gate.format_report(report)


# ── 2. 基线被动一个哈希必须红 ───────────────────────────────────────────────


def test_tampered_baseline_is_red(tmp_path, capsys) -> None:
    """把基线里某个哈希改一位 ⇒ `--check` 必须红，并指名是哪个文件。"""
    assert REAL_BASELINE.is_file(), f"仓库缺基线：{REAL_BASELINE}"
    tampered = tmp_path / "prompt_baseline.json"
    shutil.copyfile(REAL_BASELINE, tampered)

    data = json.loads(tampered.read_text(encoding="utf-8"))
    victim = sorted(data["files"])[0]
    real_hash = data["files"][victim]
    data["files"][victim] = ("0" if real_hash[0] != "0" else "1") + real_hash[1:]
    tampered.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    report = gate.check(root=REPO_ROOT, baseline_path=tampered)
    capsys.readouterr()
    assert report["ok"] is False
    assert gate.exit_code(report) == 1
    assert [item["path"] for item in report["changed"]] == [victim]
    assert victim in gate.format_report(report), "红的时候必须告诉人改的是哪个文件"

    assert gate.main(["--check", "--root", str(REPO_ROOT), "--baseline", str(tampered)]) == 1
    capsys.readouterr()


# ── 3. --update 之后必须恢复绿 ──────────────────────────────────────────────


def test_update_restores_green(tmp_path, capsys) -> None:
    """`--update` 重算后 `--check` 必须回 0（有意改动的唯一合法通道）。"""
    baseline = tmp_path / "prompt_baseline.json"
    shutil.copyfile(REAL_BASELINE, baseline)

    data = json.loads(baseline.read_text(encoding="utf-8"))
    victim = sorted(data["files"])[0]
    data["files"][victim] = "0" * 64
    baseline.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    assert gate.main(["--check", "--root", str(REPO_ROOT), "--baseline", str(baseline)]) == 1
    capsys.readouterr()

    assert gate.main(["--update", "--root", str(REPO_ROOT), "--baseline", str(baseline)]) == 0
    capsys.readouterr()
    assert gate.main(["--check", "--root", str(REPO_ROOT), "--baseline", str(baseline)]) == 0
    capsys.readouterr()


def test_sp_byte_change_turns_red(tmp_path, capsys) -> None:
    """改 sp 一个字符 ⇒ 必须红；改回去 ⇒ 必须绿（门禁抓的是字节，不是"文件被碰过"）。"""
    repo = _make_repo(tmp_path / "repo")
    assert gate.main(["--update", "--root", str(repo)]) == 0
    capsys.readouterr()
    assert gate.main(["--check", "--root", str(repo)]) == 0
    capsys.readouterr()

    config = repo / "agent" / "config" / "agent_llm_config.json"
    original = config.read_text(encoding="utf-8")
    config.write_text(original.replace("不要泛泛安慰", "尽量避免泛泛安慰"), encoding="utf-8")

    code = gate.main(["--check", "--root", str(repo)])
    out = capsys.readouterr().out
    assert code == 1, "sp 字节变了但门禁没红 —— 这就是『合规地放水』的入口"
    assert "agent/config/agent_llm_config.json" in out

    config.write_text(original, encoding="utf-8")
    assert gate.main(["--check", "--root", str(repo)]) == 0
    capsys.readouterr()


def test_new_tracked_file_is_red(tmp_path, capsys) -> None:
    """新加一个会进 prompt 的文件（技能 / 工具）也算漂移，必须显式进基线。"""
    repo = _make_repo(tmp_path / "repo")
    assert gate.main(["--update", "--root", str(repo)]) == 0
    capsys.readouterr()

    (repo / "agent" / "src" / "skills" / "demo" / "EXTRA.md").write_text("# 新技能\n", encoding="utf-8")
    report = gate.check(root=repo)
    capsys.readouterr()
    assert report["ok"] is False
    assert report["added"] == ["agent/src/skills/demo/EXTRA.md"]


def test_deleted_tracked_file_is_red(tmp_path, capsys) -> None:
    """删掉追踪文件同样是漂移（少一段 prompt 比改一段更严重）。"""
    repo = _make_repo(tmp_path / "repo")
    assert gate.main(["--update", "--root", str(repo)]) == 0
    capsys.readouterr()

    (repo / "agent" / "src" / "tools" / "demo_tools.py").unlink()
    report = gate.check(root=repo)
    capsys.readouterr()
    assert report["ok"] is False
    assert "agent/src/tools/demo_tools.py" in report["missing"]


# ── 4. lint 只告警，不进退出码 ──────────────────────────────────────────────


def test_lint_warns_on_duplicate_adjacent_lines() -> None:
    """相邻且归一化空白后完全相同的行要被报出来（纯重复通常是误粘贴）。"""
    sp = "不要泛泛安慰，先复述他刚说的那件具体的事。\n不要泛泛安慰，先复述他刚说的那件具体的事。\n"
    lint = gate.lint_sp(sp)
    assert lint["negation_raw"] == 2
    assert lint["duplicate_lines"], "相邻重复没被检出"
    assert any("相邻重复" in warn for warn in lint["warnings"])


def test_lint_warnings_do_not_change_exit_code(tmp_path, capsys) -> None:
    """sp 里有重复行 ⇒ 有告警，但干净树仍然退出 0（只告警、不阻断）。"""
    repo = _make_repo(tmp_path / "repo")
    sp = "不要泛泛安慰，先复述他刚说的那件具体的事。\n不要泛泛安慰，先复述他刚说的那件具体的事。\n"
    (repo / "agent" / "config" / "agent_llm_config.json").write_text(
        json.dumps({"sp": sp}, ensure_ascii=False), encoding="utf-8"
    )
    assert gate.main(["--update", "--root", str(repo)]) == 0
    capsys.readouterr()

    report = gate.check(root=repo)
    assert report["ok"] is True, "lint 告警不该让门禁变红"
    assert report["lint"]["warnings"], "这条断言的前提是确实有告警；没有说明 lint 没跑"
    assert gate.main(["--check", "--root", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "[WARN]" in out


def test_json_output_is_machine_readable(capsys) -> None:
    """`--json` 输出必须可解析（CI 要靠它分流，不要靠 grep 中文）。"""
    code = gate.main(["--check", "--json", "--root", str(REPO_ROOT)])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["lint"]["negation_pattern"] == gate.NEGATION_PATTERN_NAME
