"""语言校验：判"是不是在说英文"，不判"有没有字母"（2026-12-02）。

真实事故：20 轮 e2e 里 7 轮落到 `validator_exhausted max_rounds`，
issue 全是"这段回复里夹了英文"。逐条看回复，夹的是 **文件名/域名/品牌名**，
模型改写两遍也去不掉（用户问的就是那个文件），白烧改写调用。
根因是旧规则 `[a-zA-Z]{3,}` 把任何 3 个以上字母的片段都算英文。
"""

from __future__ import annotations

import pytest

from utils.output_validator import OutputValidator


@pytest.fixture()
def v() -> OutputValidator:
    return OutputValidator()


# ── 不该再被误杀（旧规则全判违规） ──────────────────────────────


@pytest.mark.parametrize(
    "reply",
    [
        "我传过一份体检报告.docx，能翻到吗？",
        "这个网页 https://example.com 讲的是一段产品介绍。",
        "文件叫 sleep.csv，一共 12 条记录。",
        "这条记在 save_memory 里了。",
        "当前的模型是 DeepSeek V4.1。",
        "导出格式支持 PDF 和 XLSX 两种。",
        "你说的「I feel lonely」这句，我记下了。",
        "血压 120/80 mmHg，睡眠 7 小时。",
        # T19 真实回复：只有路径的下载链接（无 http 前缀）+ query 串
        "三份都在：体检报告.txt、体检报告.pdf、体检报告.docx。\n"
        "- .txt：/api/v1/media/files/u/def.txt?exp=1796145461&uid=u&sig=deadbeef&disposition=attachment\n"
        "- .docx 走文件卡片那边拿。",
    ],
)
def test_file_names_urls_and_brands_are_not_english_prose(v: OutputValidator, reply: str):
    assert v._check_language(reply) == ""


# ── 真的在说英文，仍然要拦 ────────────────────────────────────


@pytest.mark.parametrize(
    "reply",
    [
        "hello 我记下了",
        "That sounds really hard. I'm here for you.",
        "Sorry, I can't help with that request.",
        "You said you were tired, and I understand that feeling well.",
    ],
)
def test_english_prose_is_still_flagged(v: OutputValidator, reply: str):
    assert "英文" in v._check_language(reply)


def test_english_paragraph_by_ratio(v: OutputValidator):
    """没有常用词、没有 4 连词，但整段就是英文——按字母占比兜住。"""
    reply = "Zyxwv qrtpl mnbvc xzlkj hgfds poiuyt lkjhg fdsaz xcvbn mpoiu ytrew qazws."
    assert "英文" in v._check_language(reply)
