#!/usr/bin/env python3
"""prompt 门禁（任务书 02 · P-07）。

## 防的是什么

任务书 02「六、验收与门禁」的原话：

> sp/角色卡**字节变更必须显式更新基线 + 回放绿**。

也就是说：改 sp 不是禁止的，**偷偷改**才是问题。此前的现实是——sp 就躺在一个
JSON 文件里，`git diff` 又一贯把它当"内容文件"折叠，评审时没人会逐字读 12,648 个
汉字；于是"把『不许』改成『尽量不』"这种**约束力降一档**的改动，可以混在任何一个
PR 里静悄悄过去（任务书里管这叫"合规地放水"）。

本门禁只管一件事：**prompt 相关文件的字节与基线是否一致**。

- 一致 → 退出 0（干净的树永远是绿的，否则门禁会被人用 `--no-verify` 绕过）；
- 不一致 → 退出 1，并**指名道姓**列出哪几个文件变了，附一条"如果是有意的，
  这样更新基线并在 PR 里说明"。

## 追踪范围（粗粒度，够用就行）

    agent/config/agent_llm_config.json      ← sp 本体（基座 system prompt）
    backend/app/domain/persona/service.py   ← 角色卡文案（ROLE_CARD_OPTIONS）
    agent/config/prompts/*.md               ← sp 的整稿/灰度候选稿
    agent/src/skills/**/*.md                ← 技能目录（会进 system prompt 的 skill_catalog）
    agent/src/tools/*.py                    ← 工具描述（docstring 进模型 schema，等价于 prompt）

对文件**字节**求 sha256 即可。为什么要包含工具：模型看到的不是"工具名"，而是
`name + description(schema)`——改一句 docstring 就是改 prompt，但它不在任何
`.md` 里，最容易漏。代价是改工具实现也会红（粗粒度），这个假阳性是可接受的：
红了以后跑 `--update` 即可，成本一行命令。

## lint：只告警，**不阻断**

任务书明确要求 lint **不设阈值门槛**——P-03 的原始口径（"否定句 ≤2/千字"）被
证明是统计口径造出来的（"别人""别的"这类词形误计、能力事实被当成禁令），拿它
当门禁只会逼人做无意义的文字游戏。所以这里只**如实报告**三个事实：

    1. sp 字数（与 base 块预算对照，超了装配会 fail-closed，但那由 test_sp_budget 管）
    2. 否定词的**原始**计数与密度（不做"该不该改"的判断）
    3. 相邻且归一化空白后完全相同的行（纯重复，通常是无意粘贴）

告警进日志、进人眼，**不进退出码**。

## 用法

    python3 scripts/prompt_gate.py            # 等价 --check；干净树退出 0
    python3 scripts/prompt_gate.py --update   # 重算并写基线（有意改动时）
    python3 scripts/prompt_gate.py --json     # 机器可读
    python3 scripts/prompt_gate.py --baseline /tmp/b.json   # 指定基线（测试用）

纯标准库，无网络、无模型、无数据库依赖——它必须能在 pre-commit 里跑。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: 仓库根（本文件是 `scripts/prompt_gate.py`）
ROOT = Path(__file__).resolve().parents[1]
#: 基线相对仓库根的路径（也可用 `--baseline` 覆盖）
BASELINE_REL = "docs/prompt/prompt_baseline.json"
#: 基线 schema 版本
BASELINE_VERSION = 1

#: 必须存在的追踪文件（缺失即"prompt 少了一块"，按漂移处理）
EXPLICIT_FILES: tuple[str, ...] = (
    "agent/config/agent_llm_config.json",
    "agent/config/prompts/sp/manifest.json",
    "backend/app/domain/persona/service.py",
)
#: 按模式追踪的文件（只算实际存在的；新增文件也算漂移）
TRACKED_GLOBS: tuple[str, ...] = (
    "agent/config/prompts/*.md",
    "agent/config/prompts/sp/*.md",
    "agent/src/skills/**/*.md",
    "agent/src/tools/*.py",
)

#: sp 所在配置（lint 从这里取文本）
SP_CONFIG = "agent/config/agent_llm_config.json"

#: 否定词口径 `neg-v1`（**只增不改；改了要升版本号**）。
#:
#: · 收录的是"表达禁止/劝阻"的高频词形：不要/不许/不能/不得/不准/禁止/
#:   无需/不用/避免/勿；
#: · `别` 排除 `别人`/`别的` —— 这两个是词形误计（任务书 §一 明确点过：
#:   "别人""别的"共 4 处，不是否定句）；
#: · **不做**语义分类（禁令 / 能力事实 / 条件例外），也**不给阈值**。
#:   任务书要求 lint 只告警；分类要靠人看，写死在正则里会误伤安全流程。
NEGATION_PATTERN_NAME = "neg-v1"
NEGATION_PATTERN = re.compile(r"不要|不许|不能|不得|不准|禁止|无需|不用|避免|勿|别(?!人|的)")

#: 判定"重复约束"时要求的最小长度（太短的行重复很正常，如 "。"）
_MIN_DUP_LEN = 8


# ── 文件枚举与哈希 ──────────────────────────────────────────────────────────


def tracked_files(root: Path | None = None) -> list[str]:
    """全部追踪文件的相对路径（POSIX 风格，已排序）。

    显式文件即使不存在也**列出来**——"文件没了"本身就是最严重的一种漂移，
    不能被 `if exists` 静默吃掉。
    """
    base = Path(root) if root is not None else ROOT
    found: set[str] = set(EXPLICIT_FILES)
    for pattern in TRACKED_GLOBS:
        for path in base.glob(pattern):
            if path.is_file():
                found.add(path.relative_to(base).as_posix())
    return sorted(found)


def file_sha256(path: Path) -> str:
    """文件**字节**的 sha256（不做换行归一化：换行也算字节变更）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot(root: Path | None = None) -> dict[str, str]:
    """当前追踪文件的 {相对路径: sha256}；**不存在的不进结果**（由 compare 判为 missing）。"""
    base = Path(root) if root is not None else ROOT
    out: dict[str, str] = {}
    for rel in tracked_files(base):
        path = base / rel
        if not path.is_file():
            continue
        try:
            out[rel] = file_sha256(path)
        except OSError:
            continue
    return out


def compare(baseline_files: dict[str, str], current: dict[str, str]) -> dict[str, list]:
    """基线 vs 现状的三分类差异。

    Returns:
        {"changed": [{path,baseline,current}], "missing": [path], "added": [path]}
    """
    changed: list[dict[str, str]] = []
    missing: list[str] = []
    added: list[str] = []
    for rel in sorted(set(baseline_files) | set(current)):
        old = baseline_files.get(rel)
        new = current.get(rel)
        if old is None:
            added.append(rel)
        elif new is None:
            missing.append(rel)
        elif old != new:
            changed.append({"path": rel, "baseline": old, "current": new})
    return {"changed": changed, "missing": missing, "added": added}


# ── lint（只告警、不阻断）──────────────────────────────────────────────────


def read_sp_text(root: Path | None = None) -> str:
    """从配置 JSON 取 sp 正文；取不到返回空串（lint 是软检查，不因此失败）。"""
    base = Path(root) if root is not None else ROOT
    try:
        data = json.loads((base / SP_CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(data.get("sp") or "")


def lint_sp(sp_text: str) -> dict[str, Any]:
    """sp 的三项事实性告警（字数 / 否定词密度 / 相邻重复行）。

    ⚠️ 返回值**不进退出码**。这里的数字是"给人看的现状"，不是"该不该改"的判据：
    任务书 §一 已证明原始密度口径把能力事实（"你不能上网搜索"）和词形误计
    （"别人""别的"）都算成了禁令，用阈值卡它只会诱导改写文字而不是改善行为。

    Args:
        sp_text: sp 正文（可为空）。

    Returns:
        dict：sp_chars / negation_raw / negation_per_kchar / negation_pattern /
        duplicate_lines（相邻归一化后完全相同的行）/ warnings（人读文案列表）。
    """
    warnings: list[str] = []
    chars = len(sp_text)
    hits = NEGATION_PATTERN.findall(sp_text) if sp_text else []
    negation_raw = len(hits)
    per_kchar = round(negation_raw / chars * 1000, 2) if chars else 0.0
    if chars:
        summary = f"sp 共 {chars} 字，否定词 {negation_raw} 处（{per_kchar}/千字，口径 {NEGATION_PATTERN_NAME}）"
    else:
        summary = f"未能读到 sp 正文（{SP_CONFIG}），字数与否定词统计跳过"
        warnings.append(summary)

    duplicates: list[str] = []
    prev_norm = ""
    prev_line = 0
    for lineno, raw_line in enumerate(sp_text.splitlines(), start=1):
        norm = re.sub(r"\s+", "", raw_line)
        if norm and norm == prev_norm and len(norm) >= _MIN_DUP_LEN:
            duplicates.append(f"第 {prev_line} 行与第 {lineno} 行归一化后完全相同：{norm[:40]}")
        if norm:
            prev_norm = norm
            prev_line = lineno
        else:
            # 空行打断"相邻"：隔了一段的重复是结构，不是误粘贴
            prev_norm = ""
            prev_line = 0
    warnings.extend(f"相邻重复约束：{item}" for item in duplicates)

    return {
        "sp_chars": chars,
        "negation_raw": negation_raw,
        "negation_per_kchar": per_kchar,
        "negation_pattern": NEGATION_PATTERN_NAME,
        "summary": summary,
        "duplicate_lines": duplicates,
        "warnings": warnings,
    }


# ── 基线读写 ────────────────────────────────────────────────────────────────


def baseline_path_for(root: Path | None = None, baseline_path: Path | str | None = None) -> Path:
    """解析基线文件路径：显式给出优先，否则 `<root>/docs/prompt/prompt_baseline.json`。"""
    if baseline_path:
        return Path(baseline_path)
    base = Path(root) if root is not None else ROOT
    return base / BASELINE_REL


def load_baseline(path: Path) -> dict[str, Any]:
    """读基线；不存在或损坏都返回空 dict（由调用方判成 drift + 提示 --update）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def build_baseline(root: Path | None = None) -> dict[str, Any]:
    """按当前树重算基线内容。"""
    base = Path(root) if root is not None else ROOT
    files = snapshot(base)
    lint = lint_sp(read_sp_text(base))
    return {
        "version": BASELINE_VERSION,
        "updated_at": datetime.now(UTC).astimezone().isoformat(timespec="seconds"),
        "note": (
            "prompt 门禁基线（任务书 02 · P-07）。改动 sp / 角色卡 / 技能 / 工具描述后"
            "必须跑 `python3 scripts/prompt_gate.py --update`，并在 PR 里说明改了哪条约束、"
            "为什么改、强度有没有降档（strength_change: none/upgrade/downgrade）。"
        ),
        "tracked": {"explicit": list(EXPLICIT_FILES), "globs": list(TRACKED_GLOBS)},
        "sp": {
            "chars": lint["sp_chars"],
            "negation_raw": lint["negation_raw"],
            "negation_per_kchar": lint["negation_per_kchar"],
            "negation_pattern": lint["negation_pattern"],
            "sha256": hashlib.sha256(read_sp_text(base).encode("utf-8", "ignore")).hexdigest(),
        },
        "files": files,
    }


def write_baseline(path: Path, data: dict[str, Any]) -> None:
    """写基线（父目录自动创建；带尾随换行，便于 diff 友好）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ── 主流程 ──────────────────────────────────────────────────────────────────


def check(root: Path | None = None, baseline_path: Path | str | None = None) -> dict[str, Any]:
    """比对当前树与基线。

    Returns:
        dict：ok / baseline / tracked / changed / missing / added / lint / sp / note。
        `ok` 为 True **当且仅当**四个分类差异全空——lint 告警不影响 `ok`
        （任务书：lint 只告警、不阻断）。
    """
    base = Path(root) if root is not None else ROOT
    path = baseline_path_for(base, baseline_path)
    baseline = load_baseline(path)
    current = snapshot(base)
    lint = lint_sp(read_sp_text(base))

    if not baseline:
        return {
            "ok": False,
            "baseline": str(path),
            "tracked": len(current),
            "changed": [],
            "missing": [],
            "added": [],
            "lint": lint,
            "note": f"基线不存在或无法解析：{path}（首次启用请跑 --update）",
        }

    diff = compare(baseline.get("files") or {}, current)
    ok = not any(diff.values())
    return {
        "ok": ok,
        "baseline": str(path),
        "tracked": len(current),
        "changed": diff["changed"],
        "missing": diff["missing"],
        "added": diff["added"],
        "lint": lint,
        "note": "" if ok else "prompt 相关文件字节已变更，需显式更新基线",
    }


def exit_code(report: dict[str, Any]) -> int:
    """报告 → 退出码。lint 告警**不参与**（这是"只告警不阻断"的唯一落点）。"""
    return 0 if report.get("ok") else 1


def _short(sha: str) -> str:
    return (sha or "")[:12]


def format_report(report: dict[str, Any]) -> str:
    """人读文案（`--check` / `--update` 都用这一份）。"""
    lines: list[str] = []
    lint = report.get("lint") or {}
    summary = lint.get("summary") or (
        f"sp {lint.get('sp_chars', 0)} 字；"
        f"否定词 {lint.get('negation_raw', 0)} 处（{lint.get('negation_per_kchar', 0)}/千字，"
        f"口径 {lint.get('negation_pattern', '?')}）"
    )
    if report.get("ok"):
        lines.append(f"[OK] prompt 门禁：{report.get('tracked', 0)} 个追踪文件与基线一致")
        lines.append(f"     基线：{report.get('baseline', '')}")
        lines.append(f"     {summary}")
    else:
        if report.get("note"):
            lines.append(f"[FAIL] prompt 门禁：{report['note']}")
        else:
            lines.append("[FAIL] prompt 门禁：以下追踪文件与基线不符")
        lines.append(f"     基线：{report.get('baseline', '')}")
        for item in report.get("changed") or []:
            lines.append(f"  · 变更  {item['path']}  基线={_short(item['baseline'])} 当前={_short(item['current'])}")
        for rel in report.get("missing") or []:
            lines.append(f"  · 缺失  {rel}（基线里有，磁盘上没有）")
        for rel in report.get("added") or []:
            lines.append(f"  · 新增  {rel}（会进 prompt，但基线里没有）")
        lines.append("  ⇒ 若这些改动是有意的：python3 scripts/prompt_gate.py --update，")
        lines.append("     并在 PR 里说明改了哪条约束 / 为什么改 / 强度是否降档（strength_change）。")
        lines.append("  ⇒ 若不是有意的：git checkout -- <上面列出的文件> 后重跑。")
        lines.append(f"     {summary}")

    # lint 告警统一加 [WARN] 前缀，且**不影响退出码**
    for warn in lint.get("warnings") or []:
        lines.append(f"     [WARN] {warn}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口。`--check` 为默认动作。"""
    parser = argparse.ArgumentParser(
        description="prompt 门禁：sp / 角色卡 / 技能 / 工具描述 的字节变更必须显式更新基线（P-07）",
    )
    parser.add_argument("--check", action="store_true", default=False, help="比对基线（默认动作）")
    parser.add_argument("--update", action="store_true", default=False, help="按当前树重算并写基线")
    parser.add_argument("--json", action="store_true", default=False, help="输出机器可读 JSON")
    parser.add_argument("--baseline", default="", help=f"基线路径（默认 <root>/{BASELINE_REL}）")
    parser.add_argument("--root", default="", help="仓库根（默认本文件上一级）")
    args = parser.parse_args(argv)

    if args.check and args.update:
        print("[FAIL] --check 与 --update 互斥：先看差异，再决定要不要更新基线", file=sys.stderr)
        return 2

    root = Path(args.root).resolve() if args.root else ROOT
    path = baseline_path_for(root, args.baseline or None)

    if args.update:
        data = build_baseline(root)
        write_baseline(path, data)
        if args.json:
            payload = {"ok": True, "updated": str(path), "files": len(data.get("files") or {})}
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"[OK] 已更新基线：{path}（{len(data.get('files') or {})} 个文件）")
            print(format_report(check(root, path)))
        return 0

    report = check(root, path)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report))
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
