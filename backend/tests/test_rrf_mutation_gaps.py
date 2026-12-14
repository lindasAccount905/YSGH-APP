"""RRF 变异测试缺口补测（mutmut 试点，2026-11-25）。

本文件只针对 `backend/app/domain/search/rrf.py` 首轮变异报告中**已独立验证
原代码行为正确**的 33 条测试缺口，按 8 簇组织，函数名前缀 `test_cN_`：

  C1 参数校验（max_count / k / weights 长度）
  C2 空改写词过滤
  C3 weights 真的影响融合计分
  C4 同一票内重复 id 只投一票
  C5 同分确定性、limit 下界、分数精度、rrf_rank 从 1 起
  C6 单边时间窗仍须加权（不可当成"无时间提示"）
  C7 无候选时间保持中性；datetime 候选 + date 边界的类型归一化
  C8 指数衰减公式、默认常数、边界、小数精度及亚天对称性

第二轮（2026-11-25）：产品代码已按秒修正亚天距离并修掉 to 侧符号反转，
原先 NEEDS_HUMAN 的 2 条语义现已由产品拍板明确，故 C8 新增按秒衰减与
date 边界整天计权的断言（含上下界对称，防再次写反参数顺序）。
等价变异体仍不追分。
"""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest
from app.domain.search.rrf import normalize_alternates, rrf_fuse, time_proximity_weight


# ---------------------------------------------------------------------------
# C1 参数校验
# ---------------------------------------------------------------------------
def test_c1_normalize_alternates_max_count_validation() -> None:
    """越界上限必须拒绝；0 是合法上限，返回空列表而不是抛错。"""
    for bad in (-1, 7):
        with pytest.raises(ValueError, match="上限"):
            normalize_alternates(["a"], max_count=bad)
    assert normalize_alternates(["a", "b"], max_count=0) == []


def test_c1_rrf_rejects_invalid_k_and_accepts_k_one() -> None:
    """k<=0 必须抛 ValueError；k=1 合法，单票 rank=1 的分数是 1/2。"""
    for bad in (0, -1):
        with pytest.raises(ValueError, match="k"):
            rrf_fuse([["a"]], k=bad)
    assert rrf_fuse([["a"]], k=1)[0].rrf_score == pytest.approx(0.5)


def test_c1_weights_length_contract() -> None:
    """weights 长度必须等于票数；一致时可用，不一致时抛带诊断信息的错误。"""
    assert [item.id for item in rrf_fuse([["a"]], weights=[1.0])] == ["a"]
    with pytest.raises(ValueError, match="weights"):
        rrf_fuse([["a"]], weights=[1.0, 1.0])


# ---------------------------------------------------------------------------
# C2 空改写词过滤
# ---------------------------------------------------------------------------
def test_c2_alternates_strip_and_drop_empty() -> None:
    """空串/None/纯空白都不产生投票，且两端空白被剥离、重复词被去重。"""
    assert normalize_alternates(["", None, "   ", "  x  ", "x"]) == ["x"]
    assert normalize_alternates(None) == []


# ---------------------------------------------------------------------------
# C3 权重参与计分
# ---------------------------------------------------------------------------
def test_c3_weights_actually_change_fusion_order() -> None:
    """权重为 0 的票不贡献分数；权重为 1 的票把候选顶到第一。"""
    fused = rrf_fuse([["a"], ["b"]], weights=[0.0, 1.0])
    assert [item.id for item in fused] == ["b", "a"]
    assert fused[0].rrf_score == pytest.approx(round(1 / 61, 8))
    assert fused[1].rrf_score == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# C4 同票去重
# ---------------------------------------------------------------------------
def test_c4_duplicate_id_in_one_vote_is_counted_once() -> None:
    """同一票里重复 id 只算一次，且不得截断该票后续候选。"""
    fused = rrf_fuse([["a", "a", "b"]])
    by_id = {item.id: item for item in fused}
    assert set(by_id) == {"a", "b"}
    assert by_id["a"].votes == 1
    assert by_id["a"].ranks == (1,)
    assert by_id["a"].rrf_score == pytest.approx(round(1 / 61, 8))
    assert by_id["b"].ranks == (3,)


# ---------------------------------------------------------------------------
# C5 排序 / 名次 / 精度
# ---------------------------------------------------------------------------
def test_c5_equal_score_tie_breaks_by_id() -> None:
    """同分时按 id 升序，不依赖插入顺序。"""
    # 故意让插入顺序与 id 顺序相反，否则稳定排序恰好与正确行为一致。
    assert [item.id for item in rrf_fuse([["b"], ["a"]])] == ["a", "b"]


def test_c5_nonpositive_limit_returns_empty() -> None:
    """limit<=0 返回空列表，不能保底成 1 条。"""
    for limit in (0, -1):
        assert rrf_fuse([["a"], ["b"]], limit=limit) == []


def test_c5_rrf_score_precision_is_eight_decimals() -> None:
    """冻结 8 位小数，保证跨环境可复现。"""
    assert rrf_fuse([["a"]])[0].rrf_score == round(1 / 61, 8)


def test_c5_rrf_rank_is_one_based() -> None:
    """rrf_rank 从 1 起，精排测试只比较冻结前后相等，没钉死绝对值。"""
    assert [item.rrf_rank for item in rrf_fuse([["a"], ["b"]])] == [1, 2]


# ---------------------------------------------------------------------------
# C6 单边时间窗
# ---------------------------------------------------------------------------
def test_c6_one_sided_time_window_still_decays() -> None:
    """只有 from 或只有 to 也必须衰减；"两端都为 None"才是中性。"""
    now = datetime.now(UTC)
    old = now - timedelta(days=365)
    future = now + timedelta(days=365)

    from_only = time_proximity_weight(old, now, None)
    to_only = time_proximity_weight(future, None, now)

    assert 0.0 < from_only < 1.0
    assert 0.0 < to_only < 1.0
    # 两侧等距必须对称：曾出现过 to 侧 _days_between 传参顺序写反，
    # 得到负距离被 max(0.0, ...) 钳成 0，令窗口后侧的权重恒为 1.0。
    assert from_only == to_only
    # 单边窗与显式双边窗的同一侧距离应给出相同权重。
    assert from_only == time_proximity_weight(old, now, now)
    assert to_only == time_proximity_weight(future, now, now)


# ---------------------------------------------------------------------------
# C7 中性值与类型混用
# ---------------------------------------------------------------------------
def test_c7_unknown_candidate_time_is_neutral() -> None:
    """候选没有时间时返回中性 1.0，绝不能放大权重。"""
    now = datetime.now(UTC)
    assert (
        time_proximity_weight(None, now - timedelta(days=1), now + timedelta(days=1))
        == 1.0
    )


def test_c7_datetime_candidate_with_date_bounds() -> None:
    """datetime 候选 + date 边界时先归一化到 date 再比较，不得抛 TypeError。"""
    now = datetime.now(UTC)
    weight = time_proximity_weight(now - timedelta(days=10), now.date(), None)
    assert 0.0 < weight < 1.0


# ---------------------------------------------------------------------------
# C8 衰减公式与精度
# ---------------------------------------------------------------------------
def test_c8_exact_decay_formula_and_default_constant() -> None:
    """衰减按 exp(-distance/decay_days) 计算，默认 decay_days=730。"""
    now = datetime.now(UTC)
    old = now - timedelta(days=365)
    assert time_proximity_weight(old, now, None) == round(math.exp(-365 / 730.0), 6)


def test_c8_explicit_decay_days_and_one_day_boundary() -> None:
    """显式 decay_days 必须生效；窗外 1 天不应被当成窗口内。"""
    now = datetime.now(UTC)
    one_day_ago = now - timedelta(days=1)
    assert time_proximity_weight(one_day_ago, now, None, decay_days=1.5) == round(
        math.exp(-1 / 1.5), 6
    )


def test_c8_subday_precision_is_symmetric_on_both_sides() -> None:
    """两侧都是 datetime 时按秒算亚天距离；12h 窗外两侧对称衰减。"""
    now = datetime.now(UTC)
    expected = round(math.exp(-0.5 / 730.0), 6)
    assert time_proximity_weight(now - timedelta(hours=12), now, None) == expected
    assert time_proximity_weight(now + timedelta(hours=12), None, now) == expected


def test_c8_date_bound_uses_whole_days_not_clock_time() -> None:
    """纯 date 边界按整天计权；datetime 候选降为 date 后不抛 TypeError。"""
    now = datetime.now(UTC)
    weight = time_proximity_weight(now + timedelta(days=10), None, now.date())
    assert weight == round(math.exp(-10 / 730.0), 6)
