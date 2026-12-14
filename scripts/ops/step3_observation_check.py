"""步骤 3 观察期只读巡检（2026-12-11 重启观察用）。

背景：2026-11-24 生产部署了 `releases/ys-7de26ec`，被观察的那套部署已变化，
旧观察窗（11-13~11-20）的结论不能直接沿用。本脚本在当前部署上做**每日只读快照**，
用于重新累计 7×24h 观察证据。

设计原则：
- **只读**：不写服务器文件、不改配置、不重启服务、不落任何明文密钥；
- **可比**：首次运行用 ``--write-baseline`` 固化基线，之后逐日跑并对比漂移；
- **凭据不落盘**：密码/私钥只从环境变量或本机 ssh-agent 取，脚本不写任何密钥。

用法::

    # Day 0：固化基线（需要 paramiko）
    set YSG_SSH_PASS=...            # Windows cmd
    export YSG_SSH_PASS=...         # bash
    python scripts/ops/step3_observation_check.py \
        --write-baseline docs/evidence/step3-observation-baseline-20261211.json

    # 之后每天跑一次；有偏离返回 exit 1
    python scripts/ops/step3_observation_check.py \
        --baseline docs/evidence/step3-observation-baseline-20261211.json \
        --out docs/evidence/step3-observation-day1-20261212.json

也支持 `--identity <私钥路径>`（推荐，替代密码）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

HOST_DEFAULT = "8.159.145.112"
USER_DEFAULT = "root"
PG_CONTAINER = "yishu-postgres"
PG_DB = "yishu"

# SQL 单独成常量：一是让 S608（SQL 拼接）静态检查能看出 SQL 本身是写死的，
# 二是插值只剩容器名/库名两个模块常量，不存在外部输入。
SQL_MIGRATION = "select version_num from alembic_version;"
SQL_TABLE_COUNT = "select count(*) from information_schema.tables where table_schema='public';"
SQL_SENSITIVE_COUNT = "select count(*) from profile_sensitive;"


def _run(ssh, cmd: str, timeout: int = 30) -> str:
    _stdin, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace").strip()
    err = stderr.read().decode("utf-8", "replace").strip()
    if not out and err:
        return f"ERR: {err}"
    return out


def _first_int(text: str) -> int | None:
    for token in text.replace("\n", " ").split():
        if token.isdigit():
            return int(token)
    return None


def _first_token(text: str, default: str = "") -> str:
    tokens = (text or "").split()
    return tokens[0] if tokens else default


def collect(ssh) -> dict:
    """抓一次只读快照。所有命令均为读操作。"""
    psql = f"docker exec {PG_CONTAINER} psql -U postgres -d {PG_DB} -tAc"
    snapshot: dict = {
        # noqa: UP017 —— 本机巡检跑在 paramiko 所在的解释器上（本机为 Python 3.7），
        # `datetime.UTC` 是 3.11+ 才有；仓库 lint 的 py311 口径不适用于这个运维脚本。
        "observed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),  # noqa: UP017
        "host_time": _run(ssh, "date -Is"),
        "uptime": _run(ssh, "uptime -p"),
        "services": _run(ssh, "systemctl is-active yishu-api yishu-agent yishu-worker cron").splitlines(),
        "failed_units": _first_int(_run(ssh, "systemctl --failed --no-legend | wc -l")),
        "nrestarts": _run(ssh, "systemctl show yishu-api yishu-agent yishu-worker -p NRestarts"),
        "health_api": _run(ssh, "curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8011/healthz"),
        "health_agent": _run(ssh, "curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8300/health"),
        "health_backend": _run(ssh, "curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8010/healthz"),
        "migration": _run(ssh, f'{psql} "{SQL_MIGRATION}"'),
        "public_tables": _first_int(_run(ssh, f'{psql} "{SQL_TABLE_COUNT}"')),
        "sensitive_rows": _first_int(_run(ssh, f'{psql} "{SQL_SENSITIVE_COUNT}"')),
        "crypto_source_sha": _first_token(
            _run(ssh, "sha256sum /opt/yishu/backend/app/services/profile_sensitive_crypto.py 2>/dev/null"),
            "MISSING",
        ),
        "crontab_sha": _first_token(_run(ssh, "crontab -l 2>/dev/null | sha256sum")),
        "api_working_dir": _run(ssh, "systemctl show yishu-api -p WorkingDirectory").split("=", 1)[-1],
        "worker_cwd": sorted(
            {
                line.strip()
                for line in _run(
                    ssh,
                    # `[a]pp` 防止 pgrep 匹配到巡检命令自身的 cmdline
                    "for p in $(pgrep -f '[a]pp.workers.worker'); do readlink /proc/$p/cwd; done",
                ).splitlines()
                if line.strip()
            }
        ),
        "latest_backup": _run(ssh, "ls -1t /opt/yishu/backups/yishu-*.dump 2>/dev/null | head -1"),
        "latest_backup_stat": _run(
            ssh,
            "stat -c '%s %y' $(ls -1t /opt/yishu/backups/yishu-*.dump 2>/dev/null | head -1) 2>/dev/null",
        ),
        "queue_high": _first_int(_run(ssh, "docker exec yishu-redis redis-cli -n 0 LLEN rq:queue:high")),
        "queue_low": _first_int(_run(ssh, "docker exec yishu-redis redis-cli -n 0 LLEN rq:queue:low")),
        "disk_root": _run(ssh, "df -h / | tail -1"),
        "mem": _run(ssh, "free -m | sed -n 2p"),
    }
    return snapshot


def evaluate(snap: dict, baseline: dict) -> list[dict]:
    """逐项判定；返回 [{check, ok, detail}]。baseline 缺项时跳过对比。"""
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    services = snap.get("services") or []
    add("services_active", len(services) == 4 and all(s == "active" for s in services), ",".join(services))
    add("health_api", snap.get("health_api") == "200", str(snap.get("health_api")))
    add("health_agent", snap.get("health_agent") == "200", str(snap.get("health_agent")))
    add("health_backend", snap.get("health_backend") == "200", str(snap.get("health_backend")))
    add("no_failed_units", snap.get("failed_units") == 0, str(snap.get("failed_units")))
    add("sensitive_rows_zero", snap.get("sensitive_rows") == 0, str(snap.get("sensitive_rows")))

    for key, label in (
        ("migration", "migration_unchanged"),
        ("public_tables", "schema_tables_unchanged"),
        ("crypto_source_sha", "crypto_source_unchanged"),
        ("crontab_sha", "crontab_unchanged"),
        ("worker_cwd", "worker_cwd_unchanged"),
        ("nrestarts", "nrestarts_unchanged"),
    ):
        if key in baseline:
            add(label, snap.get(key) == baseline[key], f"now={snap.get(key)!r} baseline={baseline[key]!r}")

    backup_stat = (snap.get("latest_backup_stat") or "").split()
    size = int(backup_stat[0]) if backup_stat and backup_stat[0].isdigit() else 0
    add("backup_nonempty", size > 0, f"bytes={size} {snap.get('latest_backup')}")
    host_date = (snap.get("host_time") or "")[:10]
    add(
        "backup_fresh_same_day",
        bool(host_date) and host_date in (snap.get("latest_backup") or ""),
        f"host_date={host_date} latest={snap.get('latest_backup')}",
    )
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description="步骤 3 观察期只读巡检")
    parser.add_argument("--host", default=HOST_DEFAULT)
    parser.add_argument("--user", default=USER_DEFAULT)
    parser.add_argument("--identity", default="", help="SSH 私钥路径（优先于密码）")
    parser.add_argument("--password-env", default="YSG_SSH_PASS", help="存放密码的环境变量名")
    parser.add_argument("--baseline", default="", help="基线 JSON；给出则逐项对比")
    parser.add_argument("--write-baseline", default="", help="把本次快照写成基线 JSON")
    parser.add_argument("--out", default="", help="把本次快照+判定写成 JSON")
    args = parser.parse_args()

    try:
        import paramiko
    except ImportError:
        print("缺少 paramiko：pip install paramiko", file=sys.stderr)
        return 2

    password = os.environ.get(args.password_env, "")
    if not args.identity and not password:
        print(f"需要 --identity 或环境变量 {args.password_env}", file=sys.stderr)
        return 2

    client = paramiko.SSHClient()
    # 只信任本机 known_hosts 里已有的主机指纹；未知主机直接拒绝（不自动信任）。
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    try:
        client.connect(
            args.host,
            port=22,
            username=args.user,
            password=password or None,
            key_filename=args.identity or None,
            timeout=15,
            allow_agent=False,
            look_for_keys=bool(args.identity),
        )
        snapshot = collect(client)
    finally:
        client.close()

    baseline = {}
    if args.baseline:
        with open(args.baseline, encoding="utf-8") as handle:
            baseline = json.load(handle)
    checks = evaluate(snapshot, baseline)
    failed = [item for item in checks if not item["ok"]]

    report = {
        "snapshot": snapshot,
        "checks": checks,
        "summary": {
            "checked": len(checks),
            "failed": len(failed),
            "failed_names": [item["check"] for item in failed],
        },
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.write_baseline:
        with open(args.write_baseline, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
        print(f"[baseline] {args.write_baseline}", file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        print(f"[snapshot] {args.out}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
