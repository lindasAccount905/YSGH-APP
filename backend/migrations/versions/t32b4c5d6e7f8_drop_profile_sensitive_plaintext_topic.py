"""T32 / BACKEND-B3-PROFILE-CRYPTO 放行收尾：删除 profile_sensitive 旧明文列。

放行依据（三项缺一不可，均已在仓库留存）：
  * 观察期届满复验：docs/evidence/backend-step3-observation-expiry-check-20261125.md
    （观察期 11-20 22:24 届满，11-25 复验结论为"届满未放行、待用户书面决定"）；
  * 回滚备份：deploy/backup/pg/pre_t32_enforced_20261126_235929.dump
    （965KB，pg_restore --list 可解析，archive created 2026-11-26 15:59 UTC）；
  * 用户书面放行：2026-11-26 23:39 / 23:58，两项决定——切 sensitivity_mode
    默认 enforced、授权删除旧明文列。

只删除明文列 topic 及其专属唯一约束 profile_sensitive_user_id_topic_key；
blind index 唯一约束 profile_sensitive_user_id_topic_hash_key 保留为去重兜底。
ORM 的 topic 是加解密 property（读 topic_enc / 写 topic_enc+topic_hash），
不映射物理列，因此删列后上层 API/导出/回响调用方零改动。

⚠️ 2026-11-29 强化（吸收 PR #6 / 提交 9e59318 by SanJiaoHanShu）：
原实现只是 `drop_constraint + drop_column`，**不校验明文与密文是否一致**——
若库里存在"明文 topic 与 topic_enc 解密结果不同"的行，删列会**静默销毁唯一可比对的证据**。
现改为：锁表 → 逐行校验（解密、哈希一致、明文与解密归一化后相同）→ 任一不符即
RuntimeError 中止升级，校验全过才删。校验逻辑与 PR #6 等价，但保留了本仓库的
revision 链（t32b4c5d6e7f8），避免同一列被两条迁移重复删除。

Revision ID: t32b4c5d6e7f8
Revises: a6b7c8d9e0f1
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "t32b4c5d6e7f8"
down_revision: str | Sequence[str] | None = "a6b7c8d9e0f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PLAINTEXT_UQ = "profile_sensitive_user_id_topic_key"


def _verify_plaintext_matches(connection) -> None:
    """删列前逐行校验明文与密文一致；不一致直接抛错，绝不静默删。

    为什么必须校验：`topic` 是本轮加密迁移的**唯一可比对证据**。删掉之后若发现
    历史行的 `topic_enc` 解密不出原意（密钥换过 / 回填写错），就没有任何办法证明
    丢了什么。宁可让升级失败、人工介入，也不能把证据一并删掉。

    无明文列时直接返回（列已退役或全新库由 ORM 建表，无需校验）。
    """
    from cryptography.exceptions import InvalidTag

    from app.services.profile_sensitive_crypto import (
        decrypt_topic,
        normalize_topic,
        topic_digest,
    )

    columns = {c["name"] for c in sa.inspect(connection).get_columns("profile_sensitive")}
    if "topic" not in columns:
        return

    # 校验期间禁止并发写：否则"校验通过 → 删列"之间可能混入未校验的行。
    connection.execute(
        sa.text("LOCK TABLE profile_sensitive IN ACCESS EXCLUSIVE MODE NOWAIT")
    )
    rows = connection.execute(
        sa.text("SELECT id, topic, topic_enc, topic_hash FROM profile_sensitive")
    )
    for row in rows.mappings():
        try:
            decrypted = decrypt_topic(row["topic_enc"])
            digest = topic_digest(decrypted)
        except (InvalidTag, ValueError):
            raise RuntimeError(
                f"profile_sensitive.id={row['id']} 的 topic_enc 无法解密，拒绝删除明文列"
            ) from None
        if digest != row["topic_hash"]:
            raise RuntimeError(
                f"profile_sensitive.id={row['id']} 的 topic_hash 与解密结果不一致，拒绝删除明文列"
            )
        if row["topic"] is not None and normalize_topic(row["topic"]) != normalize_topic(decrypted):
            raise RuntimeError(
                f"profile_sensitive.id={row['id']} 的明文 topic 与密文解密结果不一致，拒绝删除明文列"
            )


def upgrade() -> None:
    """校验明文/密文一致后，删除明文列及其旧唯一约束；topic_hash 唯一约束保留。

    ⚠️ 校验只在**在线**升级时做：`alembic upgrade --sql`（离线生成 SQL，发版流水线用）
    既不连库也没有密钥环，此时只能产出 DDL。离线 SQL 由发版流程人工复核后执行，
    执行前后的一致性核验由发版清单负责（见 docs/evidence/ 下的放行记录）。
    """
    offline = bool(getattr(op.get_context(), "as_sql", False))
    if not offline:
        from app.services.profile_sensitive_crypto import validate_profile_field_keys

        validate_profile_field_keys()
        _verify_plaintext_matches(op.get_bind())
    op.drop_constraint(_PLAINTEXT_UQ, "profile_sensitive", type_="unique")
    op.drop_column("profile_sensitive", "topic")


def downgrade() -> None:
    """回滚：重建可空明文列与旧唯一约束（密文列/blind index 不动）。"""
    op.add_column("profile_sensitive", sa.Column("topic", sa.String(), nullable=True))
    op.create_unique_constraint(_PLAINTEXT_UQ, "profile_sensitive", ["user_id", "topic"])
