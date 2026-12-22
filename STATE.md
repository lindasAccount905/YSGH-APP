# STATE — 忆述光华 · 当前状态（唯一来源）

> **规则**：本文件是「现在我们到哪了」的唯一来源。历史流水不另存台账——过去的取舍只从 `git log` 回看。
> 历史长文不堆在这里；考古用 `git log`。

**最后更新**：2026-12-22
**分支**：以 git branch --show-current 为准，基于 develop@92495fe。提交以 git log -1 为准。

---

## 正在做什么

**2026-12-22 · Prompt 审查整改第二轮及模型补验**

- 已接入 LangChain 结构化回复、LangSmith 固定版本与可选摘要。网关使用 LiteLLM Router，工具重试使用 Tenacity，工具熔断改用 PyBreaker。默认回复为 json_object，不兼容的模型可用 AGENT_REPLY_FORMAT=text。
- Linux Agent 常规回归 612 项通过。另两项在线测试已用 DeepSeek 直连通过，其他四家未配置凭证，公司网关未验。Promptfoo 双模式共 110 条断言通过。尚未完成云端联调、线上额度、强制审批和新版真机验收。见[第一轮](docs/汇报/Prompt工程审查整改对照_20261221.md)和[第二轮](docs/汇报/Prompt工程审查整改第二轮_20261221.md)。

**2026-12-19 · App 对话和文字记忆**

- 通过 App 接口复跑 24 条合成场景，收尾组 6 条均以陈述句结束。保留必要的澄清、授权和安全提问。
- 以当轮保存工具的回执生成正文与卡片。已验证首次写入、重复请求、另开会话回读、写入失败和恢复。Android 调试基座实测三条文字记忆，逐条核对用户消息与 App 镜像，重启后可打开详情。见 [验证记录](research/p02_full/2026-12-19-app-chat.json)。

**2026-12-18 · Prompt P-01 和 P-10**

- DeepSeek 直连接口复验 24 条，八块拼装与原文逐字一致。问句收尾仍命中 6 条。
- 称谓表区分姓名与指定称呼，40 条独立合成回复无错称，37 条使用了首选。验收边界及逐条记录见 [Prompt 任务书](docs/任务书/02-Prompt工程任务书.md)。当时未接入 App 存储，发现的回执文案冲突已于 12 月 19 日复验。

**2026-12-14：合并 origin/develop（13 提交）**

- 本地 70 个提交（Harness / Prompt / 12-13 汇报）与远程 `7750a2d` 重构、`8c552db`/`186bc25`/`a1cc798`/`cecfdfa` CI/RAG 修复合并。
- 冲突按“本地 H-08 删除 + 本地 prompt 新逻辑”解决：`artifacts.py` 保持删除；agent 代码取本地较新实现；远程格式化类改动不单独保留。
- 合并后需复跑 agentv3 / review_agent，再推送。

**2026-12-11 步骤 3 只读复核 + 观察期重启（远程保留）**：
- **复核实测**：四服务健康、cron、备份恢复（本机 PG17 隔离库，54 表 / 迁移号 / 列结构指纹 / 行数全部一致）、
  敏感链路 44 passed、加密模块 sha256 与 11-13 基线一致。详见
  `docs/evidence/backend-step3-observation-expiry-check-20261211.md`。
- **旧观察结论不沿用**：窗内 6 次 `yishu-api` 重启无记录；11-24 部署了 `releases/ys-7de26ec`，
  12-10 又整体重启。**12-11 16:13 起在当前部署重起 7×24h 观察**（worker 对齐后重写基线），脚本
  `scripts/ops/step3_observation_check.py`，基线 `docs/evidence/step3-observation-baseline-20261211.json`，
  口径见 `docs/evidence/step3-observation-restart-20261211.md`。
- **两个未闭环**：① 密钥/合成密文复核缺 11-13 加密保管包；② 观察窗内 dump 已被 7 天保留删除。
- **生产漂移已修复（16:12:48）**：worker 原从 `/opt/yishu/backend` 启动，api/agent 从
  `releases/ys-7de26ec/backend` 启动；用户点名授权后已把 unit 的 `WorkingDirectory` 对齐到
  release 树并重启 worker（备份 `yishu-worker.service.pre-align-20261211`），两个进程 cwd 已一致，
  队列 0/0，健康检查 200。观察起点顺延到 16:13，基线已重写。**agent 仍从 `/opt/yishu/agent/src`
  启动（11-01 的树），未授权未动。**
- **迁移红线**：生产 `e7b8c9d0e1f2` 落后仓库 head `e2f3a4b5c6d7` 共 10 个，其中含
  `t32b4c5d6e7f8_drop_profile_sensitive_plaintext_topic` ⇒ **生产禁止直接 `alembic upgrade head`**。

**2026-12-11 本地 `yishu` 库备份后重建**：先整库 `pg_dump -Fc` 并实测恢复到临时库
（2010 users / 743 contents / 33 敏感行 / 57 表全部回来），再重建到 head `e2f3a4b5c6d7`
（51 表，与 `ysg_merge_test` 一致）。备份：`<工作区>/backups/yishu_20261211_154747.dump`（含 `.sha256`）。
**重建必须走 `scripts/init_db.py`**（建角色 + schema 属主 + 迁移）：直接 `createdb + alembic`
会让表属主是 `ysg`，而应用连的是 `yishu_app` ⇒ `permission denied for table users`，
rag 用例与 api_smoke 全红（12-11 实测踩过，已按权威路径重做）。

**2026-12-13 full_gate 修复（B9 口径）**：CI 的 B9 步骤按**顶层键**校验
`command/generated_at/env`，而 `research/rag_benchmark/run_eval.py` 把三个字段
排在 `report["truth"]` 里 ⇒ 从 11-25 接线起就必然报"缺口径自证字段"。已在顶层
补一份（truth 内保留，兼容既有读者）。本机按 CI 原命令跑通：报告已产出、
`missing=[]`、口径检查 rc=0；指标本身仍是 hit_rate@3=0.9535 / 负样本误召回 0.5714
（§32.5 已书面豁免，不阻断）。

**2026-12-11 full_gate 修复**：`scripts/check_verify_ledger.py` 仍指向 `6c97e4d` 已删除的
`docs/parallel-dev-收尾/26_C-6_239项测试四态台账_20261023.md` ⇒ CI 该 blocking 步骤必然
`exit 2`。改为两级：台账存在则逐项对拍；台账已删则校验快照自洽（总数/四态/id 数/不重叠），
保留"防把未执行偷改成已过"的作用。

**2026-12-11 CI 修复**：`agent_gate` 7 个失败已改（鉴权不回落 contextvar、工具计数口径、
两条用例的完成态措辞、CI 关闭后端检索时两处 fixture 显式开启）；`full_gate` 清理步骤
`app.services.vector_store` → `app.infra.vector_store`（合并后 services→infra 迁移的漏改）。

**2026-12-02 合并远程 force-push**：远程 `develop` 从 `6c2a02d` 长出新历史（`0b86a8c`，163 个提交）并改写历史；本地 8 个提交（RAG 消融、门禁修复、真值转换）与之分叉。已合并并解决 29 个冲突：agent 旧模块按远程重构删除、恢复 `agent/src/storage` 与 `init_test_db` CI 步骤、后端 `services→infra` 迁移、RAG 消融代码自动落到 `domain/search` + `infra/vector_store`；远程已独立修复消息 UUID bug（取远程），本地保留并发双写修复与漂移守卫。待跑全量门禁/CI 后推送。

**2026-11-25 步骤3观察期已届满（11-20 22:24），复核待执行**：截至本日未见届满复核证据；复核清单见 `docs/步骤3_观察届满复核清单_20261125.md`。在完成密文/hash、API/回响/导出、备份与密钥恢复复核前，**不登记步骤 8、不删除旧 topic 列**。本段只更新状态，不代替实测。

**2026-12-01：台账 25 条缺陷修完 23 条。**


- 确定性违规 11 → 0（同一套 checks.py 回放两段 20 轮对话）；真实入口 20/20 轮、18/18 工具、7/7 技能。
- 技能重写：7 篇禁令 6–14 → 0–3，对话样例 0–2 → 2–4。
- 删除口径改为按 `undoable` 字段说话（记忆软删 30 天 / 收藏硬删），根治 A11/A17 矛盾。
- 剩 D-020（语义裁判未校准）、D-023（用例只有 20 条），都要人工标注。
- 评测工具：`research/conversation_eval/`，42 条单测，`--serve` 起本地标注页。

**2026-11-30：本地栈重建 + 记忆域行为验证收口。**
从"测试里绿、真环境没跑过"推进到"真容器 + 真 PG + 真网关 + 真模型跑通"，并把过程中
暴露的部署与重试问题按标准收敛。所有结论都有可复跑命令。

已完成：

| 事项 | 结论 |
|---|---|
| 镜像重建 | `yishu-backend:new` / `yishu-agent:new` 运行中；旧镜像已删，占用 27.2GB → 13.8GB |
| 一键起栈 | `deploy/up-app-tier.sh`（embedding → backend → agent → worker），固化 5 个曾漏配的参数 |
| LLM 网关 | 官方 `litellm-database` 容器 + DB 模式；虚拟 key 可签发、可计费 |
| 记忆链路 | 真实入口跑通：记一条 `事件/疲惫/["工作"]`、记人 `王秀兰/老妈/family` |
| 20 轮行为验证 | **20/20 轮通过，触达 18/18 个工具、7/7 个技能**（2026-12-01）；脚本 `scripts/e2e/run_15_turns.py` |
| 文件类型 | 11 种样本上传 **10 通过**（json 被魔数白名单拒，`CONTENT_006`） |
| 重试 | 应用层不再重试；只留网关单层 `num_retries: 2` |
| 共情守卫 | 只硬拦安全类（禁语/评判/诊断）；温度类改为「高精度触发 + 局部改写」 |

---

## 今天修掉的缺陷（按影响排序）

| 缺陷 | 影响 | 提交 |
|---|---|---|
| 后端容器被 OOM 杀掉（`Exited 137`） | 搜索表现为"超时"，实际是进程没了；根因是后端自己加载 BGE-M3（Colima 仅 5.77GiB） | `4cbd328` |
| `AGENT_BACKEND_BASE_URL` 未配 | 客户端回落 `127.0.0.1:8010`（容器内指向自己）⇒ 所有记忆/人物工具 `network` 失败 | `0de883f` |
| 共情守卫把正常好回复判死 | 「妈住院了——…」被判没点名、「风大的海边…」被判没接住 ⇒ `CHAT_004` 422 | `4cbd328` |
| 质量校验失败会整轮重跑 agent | `save_memory` 被重放（副作用重复），一轮 21s | `eeae23a` |
| 网关启动去 GitHub 拉价格表 | 超时重试 3 次 ⇒ **首个 LLM 请求 11~16s**，看起来像模型慢 | `f2fc829` |
| DeepSeek `reasoning_content` 400 | 多轮工具循环丢字段 ⇒ 直接 400 | `f2fc829` |
| 404 业务错误被说成"功能没上线" | 「收藏不存在」被报成「关联服务不可用」 | `32c01d6` |
| 漏起 embedding 服务 | 后端回退本地加载模型 → 再次 OOM | `4cbd328` |

上一轮（11-29）的六项回归修复仍然有效，见 `progress.md` 速查卡。

---

## 当前事实（容易读错的点）

| 项 | 事实 |
|---|---|
| 容器栈 | **跑的是当前源码构建的新镜像**（backend/agent/worker/embedding/litellm 五件套）；改完代码必须重建，容器不会自动跟源码变 |
| LLM 网关 | 官方 `ghcr.io/berriai/litellm-database:main-latest`，**DB 模式**，`127.0.0.1:4001`；起法见 `deploy/litellm-gateway/start-db.sh` |
| 模型 | `deepseek/deepseek-v4.1-flash` + **思考开启**；`qwen/qwen3.8-flash` 是备用 profile |
| 嵌入服务 | 独立容器 `yishu-embedding`（`/health` 预热约 16s）；**后端不再自己加载模型**，后端 `EMBEDDING_SERVICE_URL=http://embedding:8020` |
| 虚拟 key | 已签发并生效；上游真 key 只在网关侧。签发/用量见 `deploy/litellm-gateway/README.virtual-keys.md` |
| 部署密钥 | 容器内 `PROFILE_FIELD_ENCRYPTION_KEY` / `PROFILE_FIELD_HMAC_KEY` **已配** |
| 共情守卫 | 硬拦只针对禁语/评判/诊断；`name`/`acknowledge` 属温度类，只触发一次改写，不拦用户 |
| 分类器 | 训练集仍只有 `data/setfit_seed.json` **84 条手写样本**（7 类×12）⇒ **任何"93% 精度"都不成立** |
| 分类公开语料 | 微博情感 11.9 万 / ChnSentiCorp 7,766 / 头条新闻 ~80 万已下载；`scripts/eval_setfit_corpus.py` 就绪但**按用户指示暂未执行** |

---

## 性能现状（8 核 / 16G，120 条真实内容，可复跑 `backend/scripts/bench_worker_concurrency.py`）

| 配置 | 数字 |
|---|---|
| 单条入库 | **292 ms**（此前 990 ms） |
| 并发 1 / 4 / 8 | 1.85 / **3.28** / 1.85 条/秒 —— **拐点在 4**（8 核，9 个进程会饿死嵌入服务） |
| 120 条批量 | **36.6 s**（此前 118.4 s） |
| 长录音转写 | 27.7× 实时（此前 5.2×） |
| 搜索接口 | 首条 706ms（含预热），之后 27–31ms |
| 全量后端测试 | **2274 passed / 2 failed / 6 分 02 秒** |

并发 4 的天花板已不在业务代码，而在**嵌入服务的单推理线程**（一次只跑一个前向）。

---

## 环境陷阱（会让人白查半天）

1. **全量测试会堆队列**：`test_file_intake` 在旧 worker（37s/条）跟不上时必红。判定：`docker exec yishu-v3-redis redis-cli -n 0 LLEN rq:queue:high`；清空后复测即绿。
2. **pytest 必须带 `--basetemp=/tmp/<新目录>`**，否则一次报 20 条 `FileExistsError`（不是代码问题）。
3. **`JWT_SECRET` 未配置**：容器用的是 config 里的默认 dev 值，本机造 token 不需要另设。
4. **嵌入服务自己不能带 `EMBEDDING_SERVICE_URL`**，否则启动期连自己（尚未监听）→ 直接退出。
5. **agent 读的是 `AGENT_BACKEND_BASE_URL`**，不是 `BACKEND_BASE_URL`；只配后者会静默回落 `127.0.0.1`。
6. **网关启动会去 GitHub 拉价格表**，不设 `LITELLM_LOCAL_MODEL_COST_MAP=True` 时首个请求慢 3~4 倍。
7. **Colima 只有 5.77GiB**：后端/worker 各自加载 BGE-M3 会 OOM；`--memory` 上限 + 独立 embedding 服务是硬要求。
8. **容器里只有 `python3`，没有 `python`**：`docker run ... python -m ...` 会以 `Created` 状态静默失败。

---

## 本轮固化的脚本与文档

- `deploy/up-app-tier.sh` — 一键起 embedding → backend → agent → worker（含顺序、内存上限、自愈重启）
- `deploy/litellm-gateway/start-db.sh` — DB 模式网关（含本地价格表开关）
- `deploy/litellm-gateway/README.virtual-keys.md` — 虚拟 key 的签发与两个坑
- `agent/scripts/verify_tools.py` — 18 个工具逐个真调（2026-12-01 扩到含 search_favorites / list_recent_events）
- `scripts/e2e/make_fixtures.py` + `scripts/e2e/run_15_turns.py` — 15 轮端到端行为验证

---

## 下一步（按优先级）

1. **上传文件的正文对 agent 不可见**：`find_file` 只返回文件名/大小/时间，模型无法总结文件内容——缺一个"读文件正文"的能力（15 轮验证 T12/T13 坐实）。
2. **三个工具问不到**：`update_memory_summary` / `link_memory_to_collection` / `get_knowledge_summary` 在对话里触发不到，需要改技能的触发描述（不是改测试）。
3. **补 `AGENT_DASHSCOPE_API_KEY`**（独立账号），当前网关用主账号 key 顶。
4. **分类数据**：跑 `scripts/eval_setfit_corpus.py`（10 分钟，得真实下限），或组织真人标注 300 条。
5. **`test_b5_adversarial::..._dual_write_converges`**：并发同键撞唯一约束的存量竞态，未修。
6. **15 轮验证接进 CI**：目前是手动脚本。

---

## 未通功能（用户视角）

| 功能 | 状态 |
|---|---|
| 家庭组 / 权限 / 交接 / 老人端 | 未实现（后端无 family 模块） |
| 回响"追问一条" | 未做（核心在客户端） |
| 时间错乱"时间存疑"标记 | 未合入主干（代码在归档分支） |
| 微信"收+找" | 生产不可用（卡企微三件套 / AppID） |
| 保险箱 / 授权 / 导出 | 端点齐、真链路已验通过 |
| 语音转写 | 短音频可用；长录音经回炉后可用 |
| 文件正文问答 | **不可用**（见「下一步」1） |

---

## 判断当前状态的入口

1. 本文件（现状）→ 2. `git log --oneline -5`（与上面的 HEAD 对照，不一致即以 git 为准）→ 3. `git status --short`（是否干净）→ 4. `docker ps`（五件套是否都在）。
