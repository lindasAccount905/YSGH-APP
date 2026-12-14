"""灰度分流（任务书 03 · H-10）。

为什么
------
改 prompt、改终止规则、换模型，现在都是**全量生效**。一旦那句改动让"像客服"
回来，只能等用户投诉。金丝雀的意义不是流程好看，是**能 5 分钟退回**。

做法
----
按 `user_id` 做**确定性分桶**（同一用户永远落在同一组，不会一会儿 A 一会儿 B）：
`bucket = sha1(user_id) % 100`，`bucket < pct` → B 组（新行为），其余 A 组。

灰度期间 B 组**真正生效**、A 组只观测（shadow），这样能对比"拦了多少次、
拦错了几次"，而不是拿两组不同的人盲比。

回滚（2026-12-02 对照业界后修）
------------------------------
两条路，**都不改代码**：
  ① `AGENT_ROLLOUT_FILE`（默认 `config/rollout.json`，内容 `{"pct": 0}`）——
     进程按文件 mtime 热加载，改文件即生效，**不用重启**，这是 5 分钟内可回滚的正路；
  ② `AGENT_ROLLOUT_PCT` 环境变量——改它需要重启容器，只作为兜底/本地联调。
优先级：文件 > 环境变量 > 100（全量 B）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os

logger = logging.getLogger("yishu.agent.rollout")

_CACHE: tuple[float, int] | None = None   # (mtime, pct)


def reset_cache() -> None:
    """测试/运维用：丢掉文件缓存，下一次读取重新 stat。"""
    global _CACHE
    _CACHE = None


def _from_env() -> int:
    try:
        return max(0, min(100, int(os.getenv("AGENT_ROLLOUT_PCT", "100"))))
    except (TypeError, ValueError):
        return 100


def _from_file() -> int | None:
    """读灰度配置文件（热加载）。文件不存在/格式错 ⇒ None（回落环境变量）。"""
    global _CACHE
    path = os.getenv("AGENT_ROLLOUT_FILE", "config/rollout.json")
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return None
    if _CACHE is not None and _CACHE[0] == mtime:
        return _CACHE[1]
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        pct = max(0, min(100, int(data.get("pct", 100))))
    except (OSError, ValueError, TypeError):
        logger.warning("灰度文件不可解析，回落环境变量：%s", path)
        return None
    if _CACHE is None or _CACHE[1] != pct:
        logger.warning("灰度比例热更新：%s%%（来源 %s）", pct, path)
    _CACHE = (mtime, pct)
    return pct


def _pct() -> int:
    from_file = _from_file()
    return _from_env() if from_file is None else from_file


def bucket_of(user_id: str) -> int:
    """确定性分桶 0–99。空 user_id 归 0（落到 B 组，便于本地联调）。"""
    if not user_id:
        return 0
    h = hashlib.sha1(user_id.encode("utf-8", "ignore")).hexdigest()
    return int(h[:8], 16) % 100


def variant_for(user_id: str) -> str:
    """返回 "B"（新行为）或 "A"（只观测）。"""
    return "B" if bucket_of(user_id) < _pct() else "A"


def rollout_pct() -> int:
    return _pct()
