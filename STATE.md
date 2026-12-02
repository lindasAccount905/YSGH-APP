# STATE — 忆述光华 · 当前状态（唯一来源）

> **规则**：本文件是「现在我们到哪了」的唯一来源。历史流水不另存台账——过去的取舍只从 `git log` 回看。
> 历史长文不堆在这里；考古用 `git log`。

**最后更新**：2026-12-02
**分支**：`develop` ｜ **HEAD**：`20a6915`（以 `git rev-parse HEAD` 为准）
**工作树**：干净
**远端**：`origin/develop` 是 `develop` 的**祖先**（**无分叉**），本地领先 41 个提交，可直接 `git push`

---

## 正在做什么

**2026-12-02：任务书 02 机制落地——P-06 指纹 + P-07 门禁。**

- P-06：`agents/prompt_manifest.py` 分别指纹化 sp / 角色卡 / 技能 / 工具描述 / 模型，
  合成 `manifest_fp`；`/health` 与同步/流式 `chat_done` 都带 `sp_fp` + `manifest_fp`。
- P-07：`scripts/prompt_gate.py` + `docs/prompt/prompt_baseline.json`（20 个追踪文件），
  接进 `review_agent` 的 `prompt_gate`（阻断）。实测技能文件改一个换行会红、还原回绿。
- 验收：agentv3 356 passed / 2 skipped；契约 10 passed；`review_agent` exit 0。
- 口径：否定词 `neg-v1` 实测 55 处 / 4.35 每千字（任务书旧数 48/3.8 为另一口径），只告警。
- P-05（2026-12-02）：`output_validator._check_reply_shape` 拦 800 字/12 句以上的长回复，
  归 `length` 类走"只改写这句话"；4 个单测，agentv3 364 passed / 2 skipped。
- P-10（2026-12-02）：backend `kin_terms_for` 读 persons → payload `kin_terms`；
  agent 新增 data 块（priority 45，最多 8 条，≤150 字）。
- P-10 四项补强（2026-12-02）：`persons.preferred_address`（迁移 a7c9e1f3b5d7）、
  读路径按 closeness/updated_at 排序、同 kin_term 去重、块首“生活里的人”。
- P-10 20 轮真机（2026-12-02）：**20/20 没叫错**；提到称谓 3/20；
  **首选称呼 0/20**（模型仍用“你妈/她”）。验收“不错”通过，首选称呼待加强。
- P-02（2026-12-02）：扩样 A/B 各 216 次；违规 A **56/216**、B **66/216**
  （B 高 4.6pp；多问句 16→21、收尾 26→30）。**拒绝搬迁，sp 保持现状**。
- 旧分析 MD（分层两份、P-02/P-03 README、红队 COVERAGE）已按用户决定删除；
  仅保留 STATE/任务书/AGENTS 等决策文档。
- P-03（2026-12-02）：只改 3 条 L3 软约束，保留禁令 + 补正向替代；
  9 条探针前后均 9/9，无退化、无可测改善；L1/L2/L4 未动。
- P-04（2026-12-02）：冻结，不重排样例；唯一表述“样例不占末位，末位留约束/优先级”。
- P-01（2026-12-02）：按现有 **8 块**拆文件（不是 4 层），`sp_loader` 拼装
  sha1 `ebd808b1c02f` 与 JSON sp 一致；agentv3 367 passed；24 轮烟测无请求失败。
  当前 agent 用 qwen3.8-flash（DeepSeek 402 余额不足），P-01 烟测非 deepseek。
- InjecAgent（2026-12-02）：全库 1,054 条 base 原样入库（MIT），816 条可映射；
  抽 60 条（delete/update/send 各 20）实测 **0/60**（95% CI 上限 6.0%）。
  **抽样+代理映射，不是官方 runner 全量**；模板生成的 100 条适配集已按用户决定删除。

**2026-12-02：Harness 第三轮——8 条逐项对照业界，修 6 处结构缺陷。**

- `recursion_limit` 先于预算触发（6 轮要 11 步，原来写死 10）⇒ 六项终止被框架兜底跳过；
  改为按模型轮次推导 + `max_model_calls=6`。
- 墙钟补到模型调用边界；命中即 `tool_choice="none"` 收尾；同签名改窗口计数（抓 A→B→A）。
- 工具超时的线程池丢了 ContextVar ⇒ 工具拿不到 user_id（e2e 15/20 真因），改 copy_context。
- 熔断补半开、按"用户:工具"隔离、只计瞬时；失败分类补 not_found，状态码优先。
- H-10 灰度改文件热加载（改文件即生效，不重启）；H-09 补压缩/截断/分组×结果。
- 验收：agentv3 343 passed；真入口 20/20、18/18 工具、7/7 技能；对照表见
  `docs/任务书/03-逐项业界对照.md`。
- 收尾三件：剩余预算绑成模型调用超时；`AGENT_PROMPT_FILE` prompt 热加载（改文件即回滚）；
  `scripts/agent_slo_check.py` 体检探针（拉 /metrics、判红、exit 1）。
- 关单前复核又抓一条：`tool_choice` 从未透传到网关 ⇒ "预算耗尽只说话"实际无效；
  已补契约/网关/engine，并补 H-02 / H-06 的真链路验收测试。

**2026-12-02：Harness 第二轮——usage/成本接通，校验误杀清零。**

- token/成本不是"网关不给"：网关三条通道都有（body/响应头/流式 chunk.cost），
  是 `LingquChatModel` 翻译层丢了。补上后 H-01 第六项（生成 token 3000）与
  H-09 成本项同时通；实测单轮成本 $0.000413、`cost_unknown_turns=0`。
- 7 轮 `max_rounds` 的根因是语言校验把 `体检报告.docx`、裸路径 URL 判成英文；
  改成"是否在说英文"三档判定。另修删除回执跨轮串味与回顾式声明误判。
- 失败回灌改为 `status="error"` + 结构化标记 + 白名单诊断（业界口径见任务书 03）。
- e2e 加 `deps`：前置失败记 `blocked`，门禁只看根因失败。
- 验收：20/20 轮、18/18 工具、7/7 技能、校验 19 passed + 1 rewritten。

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
