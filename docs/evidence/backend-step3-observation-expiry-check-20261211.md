# 步骤 3 观察届满复核（2026-12-11 实测）

> 依据：`docs/步骤3_观察届满复核清单_20261125.md`。
> 性质：**只读复核记录**。本记录不代替"是否进入步骤 8 / 是否删除旧 `topic` 列"的用户决定。
> 执行方式：服务器只读 SSH（未写任何服务器文件、未改配置、未重启服务）。

## 一、结论摘要

| 项 | 结论 |
|---|---|
| 服务健康 / cron / 备份 | **通过** |
| 迁移与敏感表 | **通过，但清单预期值已过期**（生产已到 `e7b8c9d0e1f2`，不是 `c1d2e3f4a5b6`） |
| 源码漂移（加密模块） | **通过**（sha256 与 11-13 基线逐字节一致） |
| 备份实际恢复 | **通过**（已在本机 PG17 隔离库实测） |
| API / 回响 / 导出 | **通过**（44 passed） |
| 观察期指标"0 重启" | **不通过**（窗内有 6 次 `yishu-api` 主动重启，未见记录） |
| 密钥 / 合成密文复核 | **阻塞**（本机找不到加密保管包） |
| 观察窗内备份恢复 | **证据缺口**（7 天保留策略已删除 11-13~11-20 的 dump） |

**总判定：不能按原清单判"全部通过"**，也不能用"观察期已过"代替实测。建议在当前部署上重起一轮观察（见 `docs/evidence/step3-observation-restart-20261211.md`）。

## 二、只读检查（服务器，2026-12-11 15:34 CST）

| 检查项 | 实测 |
|---|---|
| 主机 | `Yishuguanghua`，up 39 天，load 0.08 |
| 四服务 | `yishu-api / yishu-agent / yishu-worker / cron` 全 `active` + `enabled`；`NRestarts=0`；`systemctl --failed` 空 |
| 健康检查 | `api=200` / `agent=200` / `backend8010=200` |
| Alembic | `e7b8c9d0e1f2` |
| `profile_sensitive` | **0 行**；旧明文列 `topic` 仍在（未删，符合预期） |
| public 表数 | **54**（清单写的 33 是 `c1d2e3f4a5b6` 时代的数） |
| 加密模块 sha256 | `515d18c4…73a21`，与 11-13 基线一致 |
| `.env` | `/opt/yishu/deploy/.env`，`0600 root`，mtime 2026-11-08 |
| cron | 备份每天 03:10；四业务（requeue 每小时、cleanup 04:10、capsules 08:05、daily-review 22:00）正常调度；12-11 15:07 仍在跑 |
| 磁盘 / 内存 | 根分区 61%；内存 used 2.4G / 15G |

## 三、备份实际恢复（本机 PG17.11 隔离库）

- 取服务器最新自然备份 `yishu-2026-12-11.dump`（442395 B），下载后两端 sha256 一致：`9be0f73d…da92c`。
- 恢复到本机隔离库：`pg_restore` **rc=0、无 stderr**。
- 校验：
  - public 表 **54** 张（与生产一致）；
  - `alembic_version = e7b8c9d0e1f2`（与生产一致）；
  - 列结构指纹 `2b7e1b69…b5fa` **与生产逐字节一致**；
  - 行数 `contents=335 / users=11 / events=69 / profile_sensitive=0` **全部一致**。
- 演练后已删除临时库与本地 dump 文件。

## 四、API / 回响 / 导出

在本机隔离库 `ysg_merge_test` 上跑：

```
pytest backend/tests/test_profile_sensitive_crypto.py \
       backend/tests/test_profile_sensitive_migration.py \
       backend/tests/test_echo.py \
       backend/tests/test_export.py -q
```

结果：**44 passed / 20.00s**。

## 五、与清单/汇报不一致的四个事实

1. **观察窗内有 6 次 `yishu-api` 重启**：11-13 22:41、23:36；11-14 06:35；11-17 23:21:49、23:21:59、23:29:07。全部是 `Stopped→Started`（主动重启，非崩溃），内核无 OOM。`11-14~11-20 工作汇报` 写的是"服务器侧未执行新运维"，**没有对应记录**。
2. **被观察的部署已不存在**：11-24 部署了 `releases/ys-7de26ec`，迁移前进到 `e7b8c9d0e1f2`；12-10 07:00 三服务又整体重启过一次。
3. **worker 跑的是旧代码树**：api/agent 的 `WorkingDirectory` 是 `releases/ys-7de26ec/backend`，worker 是 `/opt/yishu/backend`；两树 `diff` 有 287 行差异，新树里的 `memory.py` / `persona.py` / `chat_history.py` 等模块旧树没有。队列当前为 0，worker 存活。
   **已于 2026-12-11 16:12:48 修复**（用户点名授权）：unit 的 `WorkingDirectory` 对齐到 release 树并重启 worker，两个进程 cwd 均为 `releases/ys-7de26ec/backend`，队列 0/0，健康检查 200；详见 `docs/evidence/step3-observation-restart-20261211.md`。
4. **生产落后仓库 10 个迁移**：生产 `e7b8c9d0e1f2`，仓库 head `e2f3a4b5c6d7`。这 10 个里包含 `t32b4c5d6e7f8_drop_profile_sensitive_plaintext_topic` ⇒ **生产上不得直接 `alembic upgrade head`**。

## 六、阻塞项（需要用户提供）

| 项 | 卡点 |
|---|---|
| 密钥/合成密文复核 | 本机找不到 11-13 的加密保管包：记录的 `<工作区>\...\private-key-custody` 已不存在，常见目录也没有 `.ysgkeys` / 保管包 zip |
| 观察窗内备份恢复 | 11-13~11-20 的 dump 已被 7 天保留策略删除，无法按清单"取观察期内最新一份"复现 |

## 七、证据文件

- 基线快照：`docs/evidence/step3-observation-baseline-20261211.json`
- Day 0 快照：`docs/evidence/step3-observation-day0-20261211.json`
- 巡检脚本：`scripts/ops/step3_observation_check.py`
