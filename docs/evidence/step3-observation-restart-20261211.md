# 步骤 3 观察期重启（2026-12-11 起）

> 背景：11-13~11-20 那轮观察的对象已被 11-24 的 `releases/ys-7de26ec` 部署替换，
> 且窗内 6 次重启没有记录（见 `docs/evidence/backend-step3-observation-expiry-check-20261211.md`）。
> 因此**在当前部署上重新累计 7×24h**，而不是沿用旧结论。

## 一、口径

| 项 | 值 |
|---|---|
| 起点 | 2026-12-11 16:13 CST（worker 代码树对齐后的 Day 0 基线） |
| 最早届满 | 2026-12-18 16:13 CST（连续 7×24h） |
| 执行方式 | `scripts/ops/step3_observation_check.py` 每日只读巡检 |
| 观察对象 | 生产 `8.159.145.112` 的 `yishu-api / yishu-agent / yishu-worker / cron` |
| 不在本轮范围 | 删旧 `topic` 列、步骤 8、任何生产写操作 |

## 二、Day 0 基线（已固化）

文件：`docs/evidence/step3-observation-baseline-20261211.json`

| 键 | 基线值 |
|---|---|
| services | `active, active, active, active` |
| migration | `e7b8c9d0e1f2` |
| public_tables | `54` |
| sensitive_rows | `0` |
| crypto_source_sha | `515d18c4158d3bcb94ad9be0dd1410aff3a482c2b7a4e4f32cf567e145f73a21` |
| crontab_sha | `171dc60102212accff4c4e66721e1da6f791c458daefb01243fc71cdca2b68e2` |
| api_working_dir | `/opt/yishu/releases/ys-7de26ec/backend` |
| worker_cwd | `/opt/yishu/releases/ys-7de26ec/backend`（16:12:48 对齐后） |
| nrestarts | `0 / 0 / 0` |

## 三、已知偏离（Day 0 时点）

1. ~~**worker 代码树漂移**~~ **已修复（2026-12-11 16:12:48，用户点名授权）**：
   `/etc/systemd/system/yishu-worker.service` 的 `WorkingDirectory` 已改为
   `/opt/yishu/releases/ys-7de26ec/backend`，unit 备份在
   `/opt/yishu/backups/yishu-worker.service.pre-align-20261211`；重启后 worker 与
   scheduler 两个进程的 cwd 均为 release 树，队列 0/0，api/agent 健康检查 200。
   观察起点因此从 15:50 顺延到 16:13（基线已重写）。
2. **agent 仍从 `/opt/yishu/agent/src` 启动**（11-01 的树），release 里也有 `agent/`。
   本轮观察先只记录，不在未授权时改动。

## 四、每日怎么跑

```bash
# 依赖：paramiko；密码只从环境变量取，不落盘（更推荐 --identity 用私钥）
export YSG_SSH_PASS=...            # Windows: set YSG_SSH_PASS=...

python scripts/ops/step3_observation_check.py \
  --baseline docs/evidence/step3-observation-baseline-20261211.json \
  --out docs/evidence/step3-observation-dayN-YYYYMMDD.json
```

- exit `0`：全部检查通过；
- exit `1`：有偏离，`summary.failed_names` 列出具体项；
- exit `2`：缺 `paramiko` 或凭据。

## 五、判定标准（与旧清单对齐）

| 检查 | 通过条件 |
|---|---|
| services_active | 四服务均 `active` |
| health_api / agent / backend | 均 `200` |
| no_failed_units | `systemctl --failed` 为 0 |
| sensitive_rows_zero | `profile_sensitive` 为 0 |
| migration_unchanged | 与基线一致（`e7b8c9d0e1f2`） |
| schema_tables_unchanged | 与基线一致（54） |
| crypto_source_unchanged | 与基线 sha256 一致 |
| crontab_unchanged | 与基线 sha256 一致 |
| worker_cwd_unchanged | 与基线一致（修复漂移后需重写基线） |
| nrestarts_unchanged | 与基线一致（0/0/0） |
| backup_nonempty | 最新 dump 字节数 > 0 |
| backup_fresh_same_day | 最新 dump 日期 == 服务器当天 |

## 六、届满后

达到 2026-12-18 15:50 且 7 天内每日快照齐全后，再按原清单第三节做
**密钥/合成密文复核**（需要加密保管包）与**错误 key 拒绝**验证；
全部通过后由用户书面决定是否进入步骤 8。**不自动删旧 `topic` 列。**
