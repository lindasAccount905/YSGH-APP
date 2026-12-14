"""用公开中文语料建「训练/评估」集，并产出诚实的分类型指标。

## 为什么不用现成数据集直接训
产品的 7 类是**业务micro-taxonomy**（todo/idea/emotion/quote/mixed/question/fact），
公开语料没有这套标签。硬套等于造假指标。这里采用可辩护的做法：

1. **只覆盖公共语料能一一对应的类**：emotion / fact / question / todo；
   idea / quote / mixed 明确记为 **uncovered**（需要真人标，不编）。
2. **训练与评估来自不同源**（跨源评估），防"同源同文风"虚高：
   - emotion：训练 ← 微博情感 100k；评估 ← ChnSentiCorp 酒店评论
   - fact   ：训练 ← 头条新闻「财经」；评估 ← 头条新闻「体育」
   - question：训练 ← 新闻句里的疑问句；评估 ← 微博里的疑问句
   - todo    ：公开语料只有祈使/计划句式，属**弱标注**，单列并标注
3. 去重 + 长度过滤（8~80 字，贴近产品里的碎片长度），固定随机种子。

## 输出
`data/setfit_corpus/{train,eval}.jsonl`（text/label/source）+ 控制台指标。

用法：
  PYTHONPATH=. .venv/bin/python scripts/eval_setfit_corpus.py [--per-class 200]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "4")

BACKEND_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BACKEND_DIR / "data" / "setfit_corpus"
SEED = 20261129

# 数据源（ModelScope 下载，见 docs/lessons.md 的取数方式）
WEIBO = Path("/tmp/ds_weibo_sentiment/weibo_senti_100k.csv")
CHNSENTI = Path("/tmp/ds_ChnSentiCorp/ChnSentiCorp_htl_all.csv")
NEWS = Path("/tmp/ds_Chinese_News_Text_Headline_Classification/Train.txt")

# 头条新闻的 domain 列取值
NEWS_DOMAIN_FIN = "财经"
NEWS_DOMAIN_SPORT = "体育"

QMARK = re.compile(r"[？?]")
QWORDS = ("吗", "呢", "什么", "怎么", "为什么", "哪", "多少", "几时", "如何", "是不是")
TODO_HINTS = ("记得", "别忘了", "明天要", "得去", "待会", "赶紧", "记得要", "别忘", "要约")
MIN_LEN, MAX_LEN = 8, 80


def _norm(t: str) -> str:
    return re.sub(r"\s+", "", t or "").strip()


def _ok(t: str) -> bool:
    n = _norm(t)
    return MIN_LEN <= len(n) <= MAX_LEN


def _is_question(t: str) -> bool:
    if QMARK.search(t or ""):
        return True
    n = _norm(t)
    return any(w in n for w in QWORDS) and n.endswith(("吗", "呢", "么", "？", "?"))


def _weibo_texts() -> list[str]:
    out = []
    with WEIBO.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out.append(row.get("sentence") or "")
    return out


def _chnsenti_texts() -> list[str]:
    out = []
    with CHNSENTI.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out.append(row.get("review") or "")
    return out


def _news_rows() -> list[tuple[str, str]]:
    """(domain, title)"""
    out = []
    with NEWS.open(encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 3:
                out.append((parts[1], parts[2]))
    return out


def build(per_class: int) -> tuple[list[dict], list[dict]]:
    rng = random.Random(SEED)
    weibo, chn, news = _weibo_texts(), _chnsenti_texts(), _news_rows()
    fin = [t for d, t in news if d == NEWS_DOMAIN_FIN]
    sport = [t for d, t in news if d == NEWS_DOMAIN_SPORT]

    def take(pool: list[str], label: str, source: str, n: int, pred=None, seen=None) -> list[dict]:
        rng.shuffle(pool)
        out = []
        for t in pool:
            if len(out) >= n:
                break
            if not _ok(t) or (pred and not pred(t)):
                continue
            key = _norm(t)
            if seen is not None:
                if key in seen:
                    continue
                seen.add(key)
            out.append({"text": t.strip(), "label": label, "source": source})
        return out

    seen: set[str] = set()
    train: list[dict] = []
    evals: list[dict] = []

    # emotion：训练 微博 / 评估 酒店评论（跨源）
    train += take(weibo, "emotion", "weibo_senti_100k", per_class, seen=seen)
    evals += take(chn, "emotion", "ChnSentiCorp", per_class // 2, seen=seen)

    # fact：训练 财经 / 评估 体育（跨 domain）
    train += take(fin, "fact", "toutiao/finance", per_class, seen=seen)
    evals += take(sport, "fact", "toutiao/sports", per_class // 2, seen=seen)

    # question：训练 新闻疑问句 / 评估 微博疑问句（跨源）
    train += take(news_titles(news), "question", "toutiao/q", per_class, pred=_is_question, seen=seen)
    evals += take(weibo, "question", "weibo/q", per_class // 2, pred=_is_question, seen=seen)

    # todo：弱标注（祈使/计划句式），公开语料无真标签，单列并标注
    train += take(weibo, "todo", "weibo/todo-weak", per_class // 2,
                  pred=lambda t: any(h in t for h in TODO_HINTS), seen=seen)
    evals += take(news_titles(news), "todo", "toutiao/todo-weak", per_class // 2,
                  pred=lambda t: any(h in t for h in TODO_HINTS), seen=seen)

    rng.shuffle(train)
    rng.shuffle(evals)
    return train, evals


def news_titles(news: list[tuple[str, str]]) -> list[str]:
    return [t for _d, t in news]


def train_and_eval(train: list[dict], evals: list[dict]) -> None:
    from datasets import Dataset
    from setfit import SetFitModel, Trainer, TrainingArguments
    from sklearn.metrics import classification_report, confusion_matrix

    labels = sorted({r["label"] for r in train})
    print(f"训练 {len(train)} 条 / 评估 {len(evals)} 条；标签 {labels}")
    print("  训练分布:", dict(Counter(r["label"] for r in train)))
    print("  评估分布:", dict(Counter(r["label"] for r in evals)))

    backbone = str(BACKEND_DIR / "models" / "bge-m3")
    ds = Dataset.from_dict({
        "text": [r["text"] for r in train],
        "label": [labels.index(r["label"]) for r in train],
    })
    model = SetFitModel.from_pretrained(backbone, labels=labels)
    args = TrainingArguments(batch_size=16, num_epochs=1, num_iterations=10, seed=SEED)
    Trainer(model=model, args=args, train_dataset=ds).train()

    texts = [r["text"] for r in evals]
    gold = [r["label"] for r in evals]
    pred = [str(p) for p in model.predict(texts)]

    print("\n=== 跨源评估（per-class）===")
    print(classification_report(gold, pred, zero_division=0, digits=3))
    print("=== 混淆矩阵（行=真值，列=预测）===")
    cm = confusion_matrix(gold, pred, labels=labels)
    print("labels:", labels)
    for name, row in zip(labels, cm, strict=True):
        print(f"  {name:<9}", " ".join(f"{v:>4}" for v in row))
    acc = sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold)
    print(f"\n总体准确率: {acc:.3f}（{sum(g == p for g, p in zip(gold, pred, strict=True))}/{len(gold)}）")
    print("未覆盖类（无公共语料，需真人标）: idea / quote / mixed")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-class", type=int, default=200)
    ap.add_argument("--skip-train", action="store_true")
    a = ap.parse_args()

    for p in (WEIBO, CHNSENTI, NEWS):
        if not p.exists():
            print(f"缺数据源：{p}\n（先按 docs 说明从 ModelScope 下载）")
            return 2

    train, evals = build(a.per_class)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "train.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in train), encoding="utf-8"
    )
    (OUT_DIR / "eval.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in evals), encoding="utf-8"
    )
    print(f"已写 {OUT_DIR}/train.jsonl（{len(train)}）与 eval.jsonl（{len(evals)}）")
    if not a.skip_train:
        train_and_eval(train, evals)
    return 0


if __name__ == "__main__":
    sys.exit(main())
