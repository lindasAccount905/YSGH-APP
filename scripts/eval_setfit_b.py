#!/usr/bin/env python3
"""B 批留出评估：现有 SetFit 分类器在人工标注碎片上的真实表现。

为什么单独一个脚本（2026-12-01）：
  `backend/tests/test_setfit.py` 的评估集来自 `backend/data/setfit_seed.json`
  （7 类 × 12 条手写种子，每类取索引 {1,4}），与训练同源；它只做 ≥0.5 冒烟。
  B 批 109 条全部人工 `confirmed`、模型从未用其训练 ⇒ 是真正的留出集。
  2026-12-01 首跑：准确率 36.7%（40/109）、macro-F1 37.3%，M1 ≥75% 未达标。

输出只含指标，不落任何原始文本（隐私）。
用法（仓库根目录）：
  python scripts/eval_setfit_b.py
  python scripts/eval_setfit_b.py --batch-file research/truth-data/b/b_v5.json
  python scripts/eval_setfit_b.py --min-accuracy 0.75   # 低于阈值时退出码 1

退出码：0 = 评估完成（未设阈值或达标）；1 = 低于阈值；2 = 环境错误（模型/数据缺失）。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for _p in (BACKEND, SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

try:  # 直跑 python scripts/x.py 时 sys.path[0]=scripts；被导入时走 scripts.x
    from gate_io import force_utf8  # noqa: E402
except ModuleNotFoundError:  # pragma: no cover - 仅包导入路径
    from scripts.gate_io import force_utf8  # noqa: E402

force_utf8()

CLASSES = ("todo", "idea", "emotion", "quote", "mixed", "question", "fact")
DEFAULT_OUT_DIR = ROOT / "research" / "rag_benchmark"
CLASS_TARGET = 20  # 规格：每类 ≥20 才能做类目级门禁


def latest_batch_file() -> Path:
    files = sorted((ROOT / "research" / "truth-data" / "b").glob("b_v*.json"))
    if not files:
        raise FileNotFoundError("research/truth-data/b/ 下没有 b_v*.json")
    return files[-1]


def compute_metrics(gold: list[str], pred: list[str]) -> dict:
    """纯函数：混淆/分类别/宏平均。便于单测，不依赖模型。"""
    if len(gold) != len(pred):
        raise ValueError("gold/pred 长度不一致")
    n = len(gold)
    correct = sum(g == p for g, p in zip(gold, pred, strict=True))
    per_class: dict[str, dict] = {}
    for cls in CLASSES:
        support = sum(1 for g in gold if g == cls)
        hit = sum(1 for g, p in zip(gold, pred, strict=True) if g == cls and p == cls)
        predicted = sum(1 for p in pred if p == cls)
        recall = hit / support if support else 0.0
        precision = hit / predicted if predicted else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        per_class[cls] = {
            "support": support,
            "correct": hit,
            "recall": round(recall, 4),
            "precision": round(precision, 4),
            "f1": round(f1, 4),
        }
    macro_f1 = sum(v["f1"] for v in per_class.values()) / len(per_class)
    confusion = Counter(f"{g}->{p}" for g, p in zip(gold, pred, strict=True) if g != p)
    gaps = {c: max(0, CLASS_TARGET - v["support"]) for c, v in per_class.items() if v["support"] < CLASS_TARGET}
    return {
        "n": n,
        "correct": correct,
        "accuracy": round(correct / n, 4) if n else 0.0,
        "macro_f1": round(macro_f1, 4),
        "per_class": per_class,
        "confusion_top": dict(confusion.most_common(20)),
        "class_gaps_to_20": gaps,
        "total_class_gap": sum(gaps.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="B 批留出集上的 SetFit 评估")
    parser.add_argument("--batch-file", type=Path, default=None,
                        help="b_vN.json（默认取版本号最大的一份）")
    parser.add_argument("--out", type=Path, default=None,
                        help="指标 JSON 输出路径（默认 research/rag_benchmark/b_batch_setfit_eval_<date>.json）")
    parser.add_argument("--min-accuracy", type=float, default=None,
                        help="低于该准确率时退出码 1（默认只报告）")
    args = parser.parse_args()

    try:
        batch_file = args.batch_file or latest_batch_file()
        data = json.loads(batch_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"[环境错误] 读取 B 批 JSON 失败：{exc}")
        return 2
    if not isinstance(data, list) or not data:
        print(f"[环境错误] {batch_file} 不是非空数组")
        return 2

    try:
        from app.services.classifier import _load, classify_batch  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001 - 依赖缺失/环境不齐
        print(f"[环境错误] 无法导入分类服务：{exc}")
        return 2
    model, _classes, _cn = _load()
    if model is None:
        print("[环境错误] SetFit 模型不可用（backend/models/setfit-classifier/ 未训练？）")
        return 2

    texts = [str(r.get("text") or "") for r in data]
    gold = [str(r.get("label") or "") for r in data]
    if any(not g for g in gold):
        print("[环境错误] B 批存在空 label")
        return 2
    unknown_gold = sorted(set(gold) - set(CLASSES))
    if unknown_gold:
        print(f"[环境错误] B 批存在未知 label：{unknown_gold}（合法：{list(CLASSES)}）")
        return 2

    pred = [str(r.get("label") or "") for r in classify_batch(texts)]
    unknown_pred = sorted(set(pred) - set(CLASSES))
    if unknown_pred:
        print(f"[环境错误] 模型输出了未知 label：{unknown_pred}")
        return 2
    metrics = compute_metrics(gold, pred)
    out = {
        "_meta": {
            "date": datetime.now().astimezone().date().isoformat(),
            "model": "backend/models/setfit-classifier",
            "train_data": "backend/data/setfit_seed.json",
            "eval_data": batch_file.name,
            "note": "留出评估：模型未用 B 批训练；只存指标，不存原始文本",
        },
        **metrics,
    }
    out_path = args.out or (DEFAULT_OUT_DIR / f"b_batch_setfit_eval_{out['_meta']['date'].replace('-', '')}.json")
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[环境错误] 写指标失败：{exc}")
        return 2

    print(f"数据：{batch_file}（{metrics['n']} 条）")
    print(f"准确率：{metrics['accuracy']:.1%}（{metrics['correct']}/{metrics['n']}）｜macro-F1：{metrics['macro_f1']:.1%}")
    print("分类别：")
    for cls in CLASSES:
        m = metrics["per_class"][cls]
        print(f"  {cls:9s} support={m['support']:3d} recall={m['recall']:.3f} "
              f"precision={m['precision']:.3f} f1={m['f1']:.3f}")
    if metrics["class_gaps_to_20"]:
        print(f"类目缺口（每类 ≥20）：{metrics['class_gaps_to_20']}，合计 {metrics['total_class_gap']} 条")
    print(f"指标已写入：{out_path}")

    if args.min_accuracy is not None and metrics["accuracy"] < args.min_accuracy:
        print(f"❌ 准确率 {metrics['accuracy']:.1%} < 阈值 {args.min_accuracy:.1%}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
