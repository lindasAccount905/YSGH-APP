> 🧹 **2026-09-04 整饬**：已完成/已闭环条目已压缩为「✅ 速查卡」（分支/SHA｜文件｜方法｜设计来源）；未实现/半通/待复验/待拍板条目保持原叙述。
> ⚠️ **2026-10-11 规则修订（重要）**：本文件**不再承载「当前状态」**——唯一来源是 [`STATE.md`](STATE.md)。
> 原头部「📌 当前状态速览（2026-08-29）」已删除：它与同文件**尾部**（更新到 10-09）自相矛盾，而旧规则写
> 「与速览冲突的旧数字以速览为准」⇒ 恰好让人**采信更旧的一侧**（实测代价：新会话按启动流程会去修早已收口的「4b 修复批次」）。
> **新规则：本文件是纯追加时间线；任何冲突一律以「最后一条」为准。** 全局数字只信 `STATE.md`。
> 术语/决策/待拍板 = `docs/决策台账.md`；缺陷台账（D-01~D-16、D-18、D-19、D-21）与环境事件（O-1/O-2）
> = `docs/parallel-dev-收尾/19_wave3_真机补验跟踪表.md` §4/§5。
> 本文件为**时间线日志**（新旧混排属历史演进），新条目追加在**末尾**；历史条目只读保留，仅加 [勘误] 注记。

## Harness Markers（机器可读 · 双语）

> 供通用 harness 工具（如 harness-creator 的 `validate-harness.mjs`）识别——其判据为英文关键词。
> **实质内容以上文中文为准**；本块只是指针，指向唯一来源，避免第二次漂移。

- Last Updated: 2026-10-14
- Current State: 见 [`STATE.md`](STATE.md)（唯一「当前状态」）
- What: harness / 门禁系统性更新 + 「新包可跑」修复（环境配置漂移根治）
- Current Objective: 让重构后的新包在真机可用；补齐长期欠账的门禁
- Next: 打通固定地址出包链 → 云打包 → **无数据线**真机验收
- Recommended Next Step: `scripts/dev/tunnel.ps1` → `write_base_url.ps1` → `preflight_pack.ps1 -AllowTunnel` → `scripts/dev/pack.ps1`
- Blockers: ngrok 静态域名与 authtoken 待用户领取；百炼凭据（Token Plan）待续期
- Files: `client/utils/config.uts` · `scripts/dev/*` · `deploy/scripts/preflight_pack.ps1` · `STATE.md` · `AGENTS.md`
- Next Session: 起服务（`start_all.ps1`）→ 起隧道 → 回写三件套 → 出包门 → 打包 → 真机验收

## ✅ 速查卡 · 2026-09-10 · 缺失页面战役全收口（波 A-E + 安全深扫 + 波 D 重构 + P2-2）

✅ 全战役并入 develop 且集成双门绿：远程链 feature=`1924073`（已删本地，远程镜像保留）→ merge `cb52d22`（波E 手工构造）→ P2-2 `ad5d64f` → §II/§JJ/§KK 台账 → `0c5bc3d`（gitignore 豁免+B905 清零）｜验证=后端全量 **832 passed 4 skipped 零失败** + 客户端编译门「编译成功」+ **云打包出包成功**（android_debug_vapor.apk 32.2MB）｜安全=深扫 0 P0 七项修复全落地（P1-1 回调 XML/P2-1 sync 投毒/P2-3 胶囊并发/P2-4 音频软删/P2-5 归属纵深/P2-6 日志/MEDIA_003）+ AST 归属门禁与错误码门禁双焊死｜波 D=归属 loader 收敛+三巨文件拆分（AST 逐函数比对零漂移）｜分支终态=develop+main 两枚，fix/4b 归档 origin/archive/fix-4b｜⚠️ 新发现（进行波）：三枚 yishu UTS 插件类未进云包 dex（旧包同病=非 merge 回归），D-18/D-19 原生波根因调研中｜台账权威=_diff_ledger.md §GG/§HH/§II/§JJ/§KK + docs/后端重构与性能优化计划_20260910.md

## ✅ 速查卡 · 2026-08-27 · 重构批次 G1（认证安全）

✅ 认证安全四件套+限流中间件：techdebt/g1 @ 67f50f1（G 集成波并入 develop）｜client/utils/auth.ts + backend/app/core/ratelimit.py + auth 服务层 + 迁移 f1a2b3c4d5e6｜refresh single-flight 共享 in-flight（并发 401 只一次 refresh）+ /auth/logout 吊销（AUTH-006）+ refresh_token HMAC-SHA256 独立密钥（hmac$ 前缀+存量兼容）+ SMS 验证码加盐 + Redis 固定窗口限流（auth/ASR/搜索三域、白名单、降级不 500、429 带 X-Request-ID）｜设计来源：重构批次 F 提示词 R6（AUTH-006/R6#2/#3/#6-#9）

## ✅ 速查卡 · 2026-08-27 07:20 · 重构批次 F 第一波集成（6 Agent）+ 遗留 bug 修复

✅ F 六 Agent 合入 develop：F-Auth d47684c / F-Rag 284fd2b / F-Asr 1a60fe2 / F-ClientA 0f64c73 / F-ClientB / F-Content 9f0b2f4｜main.py + openapi 45 路径零 diff｜10 commit 文件域复核零跨域，受影响域 227 passed；O6 queue_store.ts 单 key（yishu_offline_queue）六字段契约落地；enqueue job_id 净化器 `_safe_job_id_part` 修复 RQ 2.x ValueError；CI #41 全绿（develop @ a64f60a）｜设计来源：docs/重构批次F提示词_20260827.md

## ✅ 速查卡 · 2026-08-27 08:30 · 重构批次 F-Events（F3 聚合独立 per-user 任务 + F5 events.py 拆包）

✅ events.py 拆包 + 聚合独立任务：develop @ c0b74d1+28ba960｜backend/app/services/events/ 子包（aggregate/sync/timeline/edit，`__init__` 重导出）+ core/queue.py + workers/worker.py｜process_content 主提交后经 enqueue_unique 按 user:<uid> SETNX 去重入队 run_user_aggregation（同用户并发只跑一次聚合、失败静默、幂等可重投）；受影响域 144 passed + 契约快照零 diff｜设计来源：重构批次 F 提示词（R1#5/R5-3）

## ✅ 速查卡 · 2026-08-27 06:50 · 重构批次 F-Content（F1 照片双轨收口 + F4 job 级去重）

✅ 照片注册双轨收口 + job 级去重：techdebt/f-content @ 9f0b2f4（F 波并入 develop）｜backend/app/services/photo_content.py（新）+ core/queue.py + pipeline.py｜抽唯一注册编排（dedup_key 409/cos_key 幂等、moderate、original/thumbnail_meta/update 模式参数化）；enqueue_unique Redis SETNX 原子预占位收敛四域入队点；pipeline 尾段先入队后提交（消除 commit→enqueue 间隙丢任务）；受影响域 149 passed｜设计来源：重构批次 F 提示词（P0-6/R5-4#5/F4）
- 遗留登记：`enqueue_idempotent`（R4#4，classify/corrections 域）冒号 job_id 潜在不兼容，登记待归口（已由后续 `_safe_job_id_part` 收口）

## ✅ 速查卡 · 2026-08-27 04:40 · 重构批次 CDE 三批集成 + 遗留项处理

✅ C 客户端收敛 + D 测试基建 + E 契约与输入：31 commit 逐条文件域复核后 push develop @ 12f1006（CI run 33011027116）｜client api.ts·time.ts·search.uvue 等 + backend schemas/api/services/tests/migrations｜C1 网络层统一（rawRequest 401 重放+5xx Sentry）、C2 死代码收口、D1 存量测试迁移+D2 覆盖提速、E1 契约一致性（22 处裸码→ERR_*）、E2 client_generated_id 幂等键+部分唯一索引；精准域 439 passed；TD-P3 schema.sql 漂移闭环 57a9af1｜设计来源：docs/重构批次F提示词（R3/R8/R4/R6）

## ✅ 速查卡 · 2026-08-26 23:10 · 技术债 TD-P1B 性能与索引批次完成

✅ S6-1~S6-10 十项性能/索引优化：7324e19｜backend/app/services/events/aggregate.py·sync.py + core/storage.py + schema.sql + 迁移 a7b8c9d0e1f2 等｜聚合增量游标化（30 天窗口，O(N²)→近线性）、N+1 上提、sync.push_ops 批量预取、4 个缺失索引、reconcile O(N)、echo/画像/correction/企微 token/存储后端单例化｜设计来源：docs/技术债清理计划_20260826.md（P1B）
- 遗留登记（明确不做）：upload.py 流式合并（P2 批次或另排）；pipeline.py patch_extra 样板收敛（P2B，文件域与 P1B 冲突，P1B 合入后再做）
## ✅ 速查卡 · 2026-08-26 22:20 · Wave4 AgentK（B5d 后台域）集成 + J/H 代劳 + 决策落地

✅ B5d 后台域集成：merge wave4-agentK｜client/uni_modules/yishu-background-tasks/（新插件 19 文件）+ yishu-photo-watch 3 文件｜WorkManager 单队列 P0-P4 + dataSync 前台服务短命化 + attribution tag + 标准基座降级（nova 11 真机验证）；代劳 J 修 test_notify 时钟依赖（14 passed）、H 补 res.data object 守卫；4 决策项落地（FinetuneJob 删 ORM/presign 删/短信 501 冻结/依赖升版）；基线 502 passed + review_agent --full 全绿｜设计来源：docs/parallel-dev/ Agent K 任务卡（B5d）
- K 遗留待验：自定义基座云打包验证 FGS/WorkManager 真实执行/attribution panel（→ 后续 D-18/D-19 揭示全基座失效，见收尾 Wave 3 条）；K-2 后端 asr.py 每通道 max_duration 注入 + _CHANNELS 适配器工厂（排期）

## ✅ 速查卡 · 2026-08-26 21:40 · 技术债清理 P0 批次完成（安全/正确性 8 项）

✅ P0-1~P0-8 八项安全/正确性修复：502 passed + review_agent --full 全绿｜backend sms/STS 白名单/file_magic.py/pipeline/storage/errors.py/queue 等域｜短信 mock 生产 501+验证码哈希、COS STS 路径级白名单防前缀逃逸、上传魔数嗅探+40MP 炸弹防护、voice 失败回写、complete 幂等对齐、StorageError 包装+孤儿扫描登记、错误码登记表（40+3 码唯一真源）、RQ job_timeout+Retry(3)｜设计来源：docs/技术债审查报告_20260826.md + docs/技术债清理计划_20260826.md
- 遗留登记：STS root ARN 降级待子账号 role、thumbnail_meta 移 worker、超龄 processing 重扫、孤儿对象扫描、分队列 worker 部署（均入代码注释）

## ✅ 速查卡 · 2026-08-26 20:20 · Wave 4 集成（J/L，K 未完成）

✅ ASR 消费域 J-1~J-8 + M3 微信域合入：wave4-agentJ @ ab6d447 + wave4-agentL @ a0fe630 + 集成接线 deb6e24｜upload/complete voice 分支 + /contents voice cos_key 幂等 + pipeline enrich_content_emotion 补 consume_emotion + OpenAPI 重导出｜uploadVoicePersistent 优先 content_id；22:00 复盘登记部署侧 cron（backend/scripts/daily_review.py 幂等）；pytest 467 passed 全绿｜设计来源：docs/parallel-dev/10、12（Agent J/L 任务卡）
- 遗留：WECHAT key 待申请（code2session 已接真实链路，未配保持 mock/501）

## ✅ 速查卡 · 2026-08-26 19:00 · CI 全链路修复完成（#8-#21）——CI #21 首次双绿

✅ CI #21 Fast + Full Gate 全绿：本地 419 passed + api_smoke 6/6 + research 18 全过｜.github/workflows + scripts/warm_hf_models.py + schema.sql/setup_pg.sql + CI 镜像｜7 根因链修复（PG 就绪重试循环/迁移链不自包含回退 schema.sql 建库/步骤级 env 密码内联/profile_annotation_pool 补齐/pgvector 扩展+镜像/qdrant 升 v1.19.0/HF 模型预热步骤），全部登记 docs/lessons.md（族4/6）｜设计来源：CI 失败日志逐条根因分析；建库源=schema.sql 决策（#6/#21 验证）
- 决策留档：alembic 仅用于本地/生产增量；漂移检测另行设计（issue #2 修正）

## ✅ 速查卡 · 2026-08-25 · PR 评论 5 项修复并更新现有 PR

✅ PR#1（codex/asr-pipeline-hardening，后并入 develop）评论修复：rebase 对齐 origin/develop + numpy>=1.26 显式依赖 + SenseVoice 部署预置脚本与资产校验（缺 SENSEVOICE_MODEL_DIR 显式失败）+ DASHSCOPE_REGION Host 拼接（保留 BASE_URL 覆盖）+ 主转写/本地情绪拆两个 RQ 阶段（情绪失败不影响转写）；音频范围 49 passed｜设计来源：PR 团队审查评论
- 待办：生产发布时执行 SenseVoice 模型预置步骤

## ✅ 速查卡 · 2026-08-25 · 第二波遗留全清 + 真机/模拟器验证 + RAG 管线审查

✅ 八项遗留收尾（nova11 + 模拟器双端验证，全量 pytest 254 passed）：S-ST-1 分片上传真机链路（MediaStore SIZE 列注入绕 getFileInfo 沙箱限制）｜S-MO-1 菜单真机验证（z-index+移除 itemList 双"取消"）｜split 全链路（GET /events/{id}/items + 选片面板 + POST split）｜autoflush=False 时间窗 bug（merge/split 前加 db.flush()+2 回归测试）｜EXIF 排查实锤（scan_file 丢 GPSInfo，真实相机照片可用）｜AMAP 后端全链路 E2E（东方明珠真实逆地理）｜FilesystemStorageBackend 跨进程存储后端（.env STORAGE_BACKEND=fs）｜Android 35 模拟器 AVD yishu_test
✅ RAG 管线系统性审查修复 3 真 bug：①rerank 自 8-24 从未生效（CrossEncoder model_kwargs 在 ST 3.4.1 已移除→automodel_args）②时间正则误伤改仅句首触发 ③关键词精确命中稀释→_boost_exact_matches（词元全命中 ×1.8）；rerank 默认关（CPU ~850ms/对超 P95<3s 门禁）；修复后 hit_rate@3=0.7273 门禁 PASS｜设计来源：docs/RAG管线审查报告_20260825.md

---

## ✅ 速查卡 · 2026-08-25 · RAG 测试体系核实 + AMAP 逆地理 + Sentry 接线 + 真值数据规格 v1 + S-ST-1/S-MO-1 + review_agent 内存优化

✅ RAG 测试体系核实：research/rag_benchmark/metrics.py 指标体系全貌（recall/hit_rate/precision/mrr/ndcg 分层+行为层）；默认套件 `-m "not rag"` 排除重测试、`pytest -m rag` 需 Docker Qdrant+BGE-M3；实测回归修复——test_rag 改独立 collection yishu_test_rag（与生产 yishu_contents 隔离），修复后 14/14 过；F5 缺口核实（Qwen3-VL 已接线/corpus-A 基准已存在/LLM 精排=真实缺口/以图搜图 P95=7629ms 超门禁）
✅ AMAP 逆地理：backend/app/services/external/amap.py（geohash 精度 6 纯函数+regeo with_retry 3 次退避+get_place 缓存≤30 天合规）+ GeoCache 模型迁移 4d00dfec7b46 + pipeline._process_photo 接线 contents.place + amap_api_key AliasChoices；test_amap 9 项全过+真实调用验证（外滩→南京东路街道）
✅ Sentry 客户端接线：client/utils/sentry.ts 轻量 Envelope 协议上报（uni.request POST，零三方依赖——@sentry/vue App 端无 DOM 不可用）+ App.uvue onLaunch initSentry/onError + api.ts 5xx+网络失败上报
✅ 真值数据规格 v1（峰宝 grill-me 拍板）：docs/真值数据规格标准_v1.md（5 批字段级规格+人工采集操作流程）+ research/truth-data/ 模板 + scripts/validate_truth_data.py 校验器；定位=给产品部的人工采集手册，不做自动采集管道
✅ S-ST-1 后端分片集成：/upload/complete 接 meta→register_photo_content 建 contents+enqueue_high（语义对齐 /contents/upload）+ /upload/chunk POST 别名（uni.uploadFile 不支持 PUT）+ client/utils/uploader.ts v2（init→chunk→complete+断点续传 uni storage+GPS 入 meta+urlencoded 表单）+ chunk_size=单块（UTS 无可靠 ArrayBuffer 切片）；test_upload 13 项全过+OpenAPI 重导 41 路径
✅ S-MO-1 手动操作 UI：client/utils/event_ops.ts（confirmEvent/mergeEvent）+ 时间轴 L1/L2 卡片 ⋯ 菜单（确认/合并，target=相邻上一张 L1）；split 后置等 GET /events/{id}/items（本轮已补）
✅ review_agent 内存优化：SetFit/reranker 改 fp16（2.2GB→596MB，峰值 5.5-6GB→~1.75GB）+ smoke 跳过 reranker + OOM 友好提示；教训=commit 前确保可用内存 ≥4GB
设计来源：docs/parallel-dev/ 帧卡（S-ST-1/S-MO-1）+ 峰宝拍板记录（真值规格四决策）+ RAG 评测口径核实

### 遗留/待办
- 以图搜图延迟优化（P95 7.6s→<3s）——F5 真实缺口
- 双层 Rerank 第二层 qwen-flash 精排——F5 真实缺口
- S-MO-1 split 拆分 UI（需后端 GET /events/{id}/items）
- S-XV XView（等自定义基座波次）、S-EM-1 模拟器、离线 op_log、EXIF 兼容性排查
- 真值数据技术侧可选辅助：export 初稿脚本 / 人脸打码脚本 / 评测 --real 模式

---

## ✅ 速查卡 · 客户端第三波（2026-08-24 晚 · T-NA/T-TX/T-AU/T-SR/T-PL 多入口+玩法层）

✅ 15 任务 10 项真机验证 PASS（nova 11，提交 e6398cc；pytest 238 passed）：components/yishu-tabbar 四宫格导航（reLaunch+锈红选中态）｜pages/record+utils/text_recorder.ts 文字入口（分类 job 轮询+点标签三层裁决纠错）｜utils/voice.ts 语音入口（uni.getRecorderManager→/asr/transcribe→可编辑+情绪标签）｜pages/search+utils/search_api.ts 搜索（混合结果+trace 溯源+uni.chooseMedia 以图搜图+degraded 黄条）｜首页回响卡片（GET /echo/today+dismiss）｜pages/interview 冷启动访谈（三层披露→三问→复述确认）｜pages/messages 消息中心（未读过滤+已读）｜设计来源：docs/parallel-dev/ 帧卡（T-NA~T-PL）
- 本波 lessons +5（uni.chooseMedia/UTS setTimeout 自引用/接口结构/uiautomator 不可靠/HBuilderX CLI launch）已登记 docs/lessons.md

---

## ✅ 速查卡 · 客户端第二波 · 第二批（2026-08-24 晚 · S-AG-3/S-SY-4 客户端闭环）

✅ 端侧聚合+事件上云闭环（真机 E2E 2026-08-24 21:27 nova 11 全链路通过）：PhotoItem 增加 GPS（interface.uts+app-android/index.uts，MediaStore LATITUDE/LONGITUDE）｜uploader.ts 返回 content_id｜S-AG-3 端侧聚合运行器 client/utils/agg_runner.uts（UTS ST-DBSCAN 同 AGG-016 同参→L1 日卡片，client_event_id 幂等）｜S-SY-4 client/utils/event_sync.ts（POST /events/sync+指数退避 2/4/8s+4xx 停批）｜index 页接线（监听攒批→上传→聚合→上云→刷新）｜真机证据：10+ 批注入→multipart 200→端侧聚合 1 个 L1→上云 accepted=1→DB ev-1787578023265-857538→时间轴渲染+S-SY-5 前台自动恢复监听｜设计来源：docs/parallel-dev/ 帧卡（S-AG-3/S-SY-4/B3-6）
- 本批环境坑 lessons 已登记 docs/lessons.md（uni.uploadFile res.data 是 string/华为增强纯净模式拦安装/端侧 EXIF 兜底对 PIL 写入不生效/设备时钟错位/HBuilderX 弹窗阻塞/防火墙→adb reverse）

### 遗留（后续波次）
- S-XV XView（SQLCipher 随自定义基座波次，标准基座无三方依赖）；S-SY-4 离线 op_log 队列；S-EM-1 模拟器；S-ST-1 STS；S-MO-1 手动操作 UI
- 端侧 EXIF 兼容性（PIL 写入格式）待查
# Session Progress Log — 忆述光华

## ✅ 速查卡 · 2026-08-27 17:40 · 重构批次 H 集成（H1-H5 全并行 5 分支）

✅ 五分支 --no-ff 合入 develop（h1 models 拆包+event_aggregation 脚本迁移+pipeline 注册表+wechat 反转+upload 拆包 / h2 CI 增强 / h5 客户端收口 / h3 测试杂项 / h4 API 契约收口）+ openapi 重导 46 路径（arbitrate 迁 /classify）+ errors 增 AUTH_010-013/MSG_003；共享工作树事故（H3 ddc8e29 误落 h4 分支、test_queue 双 add 拼接）按规则处置；全量非 rag 661 passed + tsc EXIT=0｜设计来源：docs/重构批次H 提示词
- 遗留：HBuilderX 编译真机冒烟（H5 客户端行为等价，集成后补跑）；pip-audit-weekly 定时触发待 CI 观察；client tsc 非阻断试点

## ✅ 速查卡 · 2026-08-27 14:50 · 重构批次 G 集成（G1 认证安全 + G2 越权纵深）

✅ techdebt/g1（67f50f1，22 文件）+ techdebt/g2（1563cde，7 文件）合入 develop：G1 = refresh single-flight//auth/logout/HMAC 哈希/加盐/限流中间件（详见 G1 速查卡）；G2 = wechat 回调 timestamp ±300s 防重放（GET/POST 双入口）+ 安全响应头+生产关 /docs（create_app）+ /healthz 收敛 {status:ok} + sync_pull limit 422 SYNC_001；受影响域精准 113 passed + single-flight node 4/4；契约只增不减（openapi 45→46 仅 +logout）｜设计来源：重构批次 G 提示词（R6/R7）
- 遗留登记：REFRESH_TOKEN_HMAC_KEY 生产部署需在 Infisical/.env 配独立强随机密钥；限流阈值/白名单按部署环境复核

## ✅ 速查卡 · 客户端第二波 · 首批交付（2026-08-24 晚 · W5 起）

✅ 后端 S-SY-1 /api/v1/events/sync（client_event_id 幂等+部分唯一索引兜底+越权校验+L1 落库 generated_by=device+offline_queue 变更日志+云侧补 L2/L3 候选）+ S-SY-2 aggregate_user 重构（默认 mode="l2l3" 云侧只跑 L2/L3）+ 迁移 a1b2c3d4e5f6；test_event_sync 7 项+test_agg_reference 4 项（pytest 234 passed）
✅ 客户端 S-AG-1 UTS ST-DBSCAN 算法层（client/utils/agg/：agg_config.uts 参数单一来源/st_dbscan.uts/pipeline.uts 连拍折叠+GPS 漂移置空）+ S-AG-2 AGG-016 一致性（scripts/gen_agg_fixtures.py Python 同参双跑→fixtures.uts 10 用例 57 照片 + pages/debug/agg-check 自检页），nova 11 真机自检 10/10 PASS｜设计来源：docs/parallel-dev/ 帧卡（B3-6/S-AG-1/2）+ AGG-016 参考实现

## ✅ 速查卡 · 真机 E2E 全链路验收（2026-08-24 下午 · nova 11 FOA-AL00）

✅ 全链路通（B-UT/B-UP/B-F8/B-VA）：相册监听（ContentObserver）→ 游标去重 → 4s 静默窗口攒批 → multipart 上传 → 后端 EXIF → 云侧聚合 → F8 时间轴渲染｜当场修复四问题：首扫全量上传 9319 张存量相册隐私红线（游标初始化到 max(id)）、scan_file 不提取 EXIF（后端 PIL 权威解析）、并发双 ensureLogin 撞 devices 唯一约束（IntegrityError 兜底+客户端单飞）、fake 存储 512MB 上限误伤｜空状态/时间轴渲染截屏验证符合视觉规范；后端 EXIF 真值 taken_at=08-22(40)/08-23(10)｜设计来源：验收清单 B 系列 + 视觉规范 v1
- 遗留说明（保留原叙述）：手机时钟/时区错乱→日标签偏移（设备时间正常后自愈，非代码缺陷）；L2 语义归并待真实数据（P2-07 已知）；30s 门禁服务端链路 4.2s+5.6s 单进程验证，设备侧受 WiFi/扫描节奏影响

## ✅ 速查卡 · 客户端第一波（2026-08-24 · W3）

✅ 工程骨架+首链路：client/ uni-app x 工程（manifest/pages/main.uts/App.uvue + pages/index/index.uvue F8 时间轴）｜utils 五件：config.ts（baseURL 开关）/auth.ts（mock 登录+EncryptedSharedPreferences+401 refresh）/api.ts（统一请求+错误映射+全局 toast）/uploader.ts（并发≤3+重试2+进度）/timeline.ts（ISO 解析+日期分组）｜uni_modules/yishu-photo-watch UTS 插件（PhotoObserver.kt ContentObserver+游标去重+4s 攒批、SecurePrefs.kt EncryptedSharedPreferences）｜视觉规范 v1（相纸白 #F6F1E7/墨褐 #3A2E25/锈红 #B05A3A、衬线标题、撕边卡片、空状态 SVG）｜scripts/generate_test_photos.py（50 张带 EXIF，3 天 4 片段 L1/L2 真值已知）｜后端 POST /api/v1/contents/upload（multipart+meta→cos_key→contents→enqueue_high；9 测试+curl 冒烟）+ 50 张单进程全链验证（上传 4.2s+管线 5.6s）｜Harness：ruff.toml 排除 client/、review_agent _skip_path、feature_list F1/F8 in-progress｜设计来源：docs/parallel-dev/ 帧卡（B-BE/B-CL/B-UT/B-UP/B-F8）+ 视觉规范 v1

### ⛔ 阻塞/待办（需峰宝/设备）
1. ~~nova 11 adb unauthorized~~ ✅ 已授权（2026-08-24 下午真机 E2E 全链路验收完成）
2. HBuilderX 编译验证：✅ 已通过（纯 UTS 插件 + 标准基座，多轮编译修复）
3. L2 语义归并：待 50 张真实照片 + 事件真值（团队）
4. DASHSCOPE/TENCENT/COS/AMAP/SENTRY key 在 Infisical（本地 .env 为空，mock 模式开发）；真实联调按 skills/infisical-secrets/SKILL.md 注入
5. EncryptedSharedPreferences（SecurePrefs）随自定义基座波次恢复（当前 uni storage 临时）

### 📌 环境经验（2026-08-24）
- 本机 LobsterAI python 不加载 cwd/PYTHONPATH：`python -m app.workers.worker` 报 No module named 'app' → 需 `python -c "import sys; sys.path.insert(0, r'D:\GuangH-App\backend'); from app.workers.worker import main; main()" high low` 启动
- fake 存储为进程内单例：uvicorn 与独立 worker 不共享 → 本地 E2E 用单进程 TestClient 验证；dev 真联调用 minio/cos（docker hub 当前不可达，minio 镜像拉不动）

## 📌 历史快照 · 当前状态（2026-08-20）——已被 2026-08-28 收尾终版取代（见文件头速览）

✅ 三方审查修复 51 项 checklist（2026-08-20）：P0 安全+数据正确性 7/7（上传 IDOR 归属/护栏 URL 早退/wechat 鉴权/搜索 epoch 秒 payload/caption 先下载/mock 转写生产拒绝/护栏未配 key 默认拒发[用户拍板]）+ P1 技术债 17/17（时间 500/分片校验/CORS/纠错噪音闸门/错误契约/N+1/长录音 VAD 分段等）+ P2 架构重构 7/7（推理移 worker/worker 拆分 services/pipeline.py/单例收敛/Alembic 落地/asr 域游标统一/L2L3 候选落库+以图搜图接线）+ P3 顺手清理（死依赖/死代码/conftest.py/fake 容量上限）+ 设计文档同步（OpenAPI 契约异步化节/MVP方案_v3 变更记录）｜设计来源：review-report.md/refactor-plan.md（已归位 docs/）
> ⚠️ P2-07 L2/L3 为候选级 draft 落库（generated_by=cloud-proto），LLM 语义归并待真实数据到位（**仍未闭环**）

### ✅ 已完成功能（对照 MVP F1-F9，2026-08-20 时点，后端域）

✅ F2 文字碎片/SetFit 分类｜F3 FunASR+SenseVoice 语音｜F4 三层裁决纠错｜F5 BGE-M3+Qdrant 描述性搜索（hit_rate@3=0.8182）｜F7 冷启动访谈｜P2 回响｜B4 LWW 同步/分片续传/对账｜消息中心+22:00 复盘｜微信"找"（沙箱）｜事件聚合 L1+手动 merge/split/confirm｜护栏（词库+网址黑名单+打码+LLM）——均为后端域 ✅，文件与方法细节见同期 git 历史与 review-report.md

### 📋 待办（后端可继续做 / 等团队数据）

**可继续做**：
1. 语音 COS 下载接存储层收尾（worker 已用 get_object，待真实 COS 联调）
2. photo 生产 caption 真实调用已验证（Qwen3-VL 5s/张）；图片入库管线接真实 caption
3. 事件 L2/L3 落库（当前只 L1）
4. 搜索降级契约（degraded/errors 前端规范）
5. 备份体系补全（WAL 归档/PITR/Qdrant 快照异地）
6. 性能压测（100 并发 / P95 曲线）
7. OpenAPI 契约持续同步（当前 37 路径）

**等团队（数据/决策/凭证）**：
1. 50 条真实搜索查询（RAG 上线评测集，门禁硬依赖）
2. 100-200 条真实中文碎片（5 类标注，SetFit 校准）
3. 20-50 段真实录音+转写（WER 校准）
4. 50-100 张真实照片 + 3-5 天事件聚合真值
5. 10-20 条纠错样本
6. 产品部拍板：关怀文案库 / 模板骨架池 / 隐私措辞
7. 合规三申请（企微认证/ICP/软著）+ 缺的密钥（微信/企微/Sentry/高德）
8. UTS POC 需 Android 原生人力（全局 Gate）

---

## 最近会话日志

## ✅ 速查卡 · 2026-08-24 · 远程仓库核对 + review_agent 修复 + 文档台账清理

✅ 远程核对：origin=zqhmy1234/YSGH-APP 仅 main @ 3869111「MVP 后端全量交付」与本地 develop 同 commit，无他人改动｜review_agent research 段修复：test_agent.py run_research_validation 旧路径 `research.event_aggregation` → `app.services.event_aggregation.run_validation`（--only research 全过）｜台账清理：pytest 数字统一 215 passed/重复标题清理/feature_list·session-handoff 同步｜设计来源：.cowork-temp/test-report.json 证据核查
## ✅ 速查卡 · 2026-08-25 · 本地声学情绪检测完成

✅ SenseVoiceSmall-onnx 本地 CPU 情绪通道（替代过时云端 sensevoice-v1 WAV 降级）：FFmpeg 统一解码 M4A/MP3/AAC/WAV→16kHz 单声道 float32 PCM｜7 类 logits 计算情绪置信度（<0.7 只记录不触发），独立保存 emotion_confidence/source/model/actionable（不再误存 ASR 置信度）｜降级边界：情绪失败留 sensevoice_emotion:* 审计但不抹真实转写，数字静音返回 no_speech｜生产 mock 护栏 MOCK_DISABLED｜真实验证：5 秒 M4A FunASR 转写+本地推理「平静」conf≈0.8741；定向测试 40 passed｜设计来源：B5a 语音设计；资产登记 backend/models/README.md

## ✅ 速查卡 · 2026-08-24 · ASR 多格式与入库状态收口

✅ Fun-ASR Flash 主通道（fun-asr-flash-2026-06-15 Data URI，AAC/AMR/FLAC/M4A/MP3/OGG/OPUS/WAV/WebM/WMA 十格式）+ 四态状态语义（succeeded/no_speech/failed_retryable/failed_final，失败写 content.status=failed+审计，消灭"无文本但 done"假完成）+ VAD 分段（内部长 WAV 单段≤4 分钟，>8MB 压缩音频要求切分/转 WAV）+ 可审计字段（模型/通道/供应商 request id/SHA-256/usage/segments/errors）+ 生产不降级 mock｜验证：ASR 服务/API 23 项+语音入库 5 项+内容 API 8 项（monkeypatch，未做真实线上转写回归）｜设计来源：B5a 语音设计 + 状态语义四态口径
- 待验收（未闭环）：配置临时 Key 后用真实多格式/空白录音/限流断网做线上验收；真实 WER 需团队 20-50 段标注录音校准

## ✅ 速查卡 · 2026-08-20 02:5x · 教训强制 Hook + 生产兜底待办开发

✅ scripts/lessons.py（add/recent/check_lessons，epoch 时间戳防时区漂移）+ review_agent 集成——失败后未登记教训阻断 commit（pre-commit 不可绕）｜services/external/retry.py with_retry（3 次指数退避+线程池超时+可重试异常判定）应用到 dashscope（_chat_text/image_caption）+ tencent_ci（test_retry 10 项）｜事件用户手动操作接线（B3-5/AGG-013）：merge/split/confirm 三端点（原 501）+ EventEditLog + confirmed 不再被算法改动（test_event_ops 7 项）｜pytest 190 全过｜设计来源：AGENTS.md #13 教训 + B3 设计 + 用户「程序化强制」要求
**待办**：①语音 COS 下载接存储层（worker 已留接口）②photo 生产 caption 真实调用验证 ③corpus-A 61 张 caption 补齐 ④上线评测集（50 条真实查询，等团队）⑤RAG 门禁调优（hit_rate 0.6667→0.70）

## ✅ 速查卡 · 2026-08-20 02:00 · AI 管线接线 + 模型清理 + 生产兜底审计

✅ process_content 全类型管线（worker.py，替代占位实现）：text→SetFit 分类 / voice→ASR 转写+分类 / photo→caption+CI 打标，全部→事件聚合；每步独立 try/except 静默失败（status 仍 done，明细入 extra.error）｜事件聚合落库（services/events.py + Event/EventItem ORM，L0+L1 写 L1 日卡片+event_items，同日去重合并，timeline 返回真实数据）｜关键修复：classifier.py 漏设 HF_HUB_OFFLINE=1 联网卡死 + SetFit classify_batch｜C 盘 HF 缓存清理 8.6GB→2.2GB + backend/models/README.md 资产清单｜pytest 173 全过｜设计来源：用户拍板（P0 文本/语音→P1 图片→P2 事件聚合，用户无感知失败）+ docs/生产兜底审计与交付差距盘点_20260820.md
**待办**：①外部 API 统一重试封装（dashscope/CI/OCR）②events merge/split/confirm 用户手动操作 ③语音 COS 下载接存储层 ④photo 生产 caption 真实调用（现 mock）⑤corpus-A 61 张 caption 补齐


## ✅ 速查卡 · 2026-08-25 · RAG 指标提升落地（4 PR）+ LLM 改写调研修复 + 测评报告

✅ P1-A 类目路由（规则词表→content_class 过滤+空结果回退，descriptive hit_rate@3 0.5→1.0）+ P0-B 显式相关口径（evaluate_retrieval_explicit，产品口径 recall@3=0.9167）+ P0-D 命中梯度（≥50% 词元 ×1.3/全命中 ×1.8，keyword precision@3 0.44→0.78）+ P1-B2 外部测试集（T2Ranking 70 查询/88 段，run_eval --external）——commit 4d6fca3｜LLM 改写门控修复：prompt v2（短关键词原样返回）+ 双路 eff_filters + 类目路由跑原始查询 + 路由固定规则版 + llm_rewrite_enabled 默认开｜指标：B+C hit_rate@3 0.7273→0.9091、mrr 0.85；EXT recall@3=0.8857｜交付 docs/RAG测评报告_20260825.md + docs/README 索引｜设计来源：RAG 测评报告（review 委员口径）

## ✅ 速查卡 · Wave 1 集成完成（2026-08-26 03:20）

✅ wave1-agentA（B2 搜索 786f134）+ wave1-agentC（B5b 护栏 23b55f4）合入 + 集成接线（main.py 注册 profile_sensitive_router / photo 首入库 payload 后补刷新 vector_store.update_payload+build_payload / 搜索·以图搜图规则级敏感过滤 filter_sensitive_rule）｜真实 bug 修复：检索阶段 _to_filter 缺 user_id 全库召回跨用户污染（+回归测试）｜312 passed + api_smoke 6/6 + review_agent 全绿｜设计来源：docs/parallel-dev/00-02 任务卡（B2/B5b）
- 待 key/环境：corpus-A 2 张 0 字节/审查拒绝；Qwen3-VL-Embedding 图片塔待开通（现 caption 路径+缓存）；NER LLM 兜底默认关

## ✅ 速查卡 · Wave 2 集成完成（2026-08-26 06:30）

✅ wave2-agentD（B3 云侧 7e8c142：L2 地点域连续 5km/12hr + LLM 归并裁决 qwen 真实通道验证 + L3 7 天窗/生命周期 + 封面选择人脸→质量→时间 + GPS 漂移 + confirmed 保护 + 增量先匹配后分裂 + OCR 内容维 + 15 新测试）+ wave2-agentE（B3 端侧+UI ae801a7：30min 保守开关 + 预处理去重 + L2 待确认区 UI + 封面/反向入口 + 30s 验收埋点 + AGG 双跑 14 用例 + 8 API 测试）+ 接线 fe1b376（云侧 AGG_CONFIG 对齐端侧 conservative_mode）｜341 passed｜设计来源：docs/parallel-dev/03-05 任务卡（B3）
- 待办：Content.extra quality_score/face_count 无写入方（内容管线未接腾讯 CI 人脸标签，封面选择回退时间居中）——记录待后续

## ✅ 速查卡 · Wave 3 集成完成（2026-08-26 14:30）

✅ 四 worktree 集成：F（M1 补遗 690596b：LLM 精排第二层仅真实判定换序 + 托管护栏 qwen_response_check + 50 条真值评测集 hit_rate@3=0.8571 + 改写层 11/11）+ G（B4 后端 feb3a09：缩略图管线 PIL→thumbnail_key→GET 懒生成 + upload_mode/on_wifi 流量约束 + 微信媒体下载→COS + 30 天清理 job）+ H（B4 客户端 0899ba6：sync_client 字段级同步六字段队列/op_id 幂等/增量拉取/reconcile/2h 定时 + 批量暂停/一键继续 + UploadStatusBanner）+ I（B1 画像 1f958fe：枚举集 JSON L0 51 维+L1 193 维 + profile_schema 加载器 + profile_annotator 双门槛/池/节流/查重 + 冷启动兴趣稀疏 5-10 维）+ 接线 f85a393 + 迁移 c7d8e9f0a1b2（profile_l2_evidence FK ON DELETE CASCADE）｜420 passed + 覆盖率 78.46% + api_smoke 6/6 + research 18｜设计来源：docs/parallel-dev/06-09 任务卡（B1/B4/M1）
- 待 key/环境：COS/微信企微/Sentry 未配（代码先行 mock 测）；托管护栏实网验证待 key；B/C/D 采集语料落地后重跑评测基线；纠错测量需真实 correction_log 数据；真机 nova 11 补验（H 的 WiFi 原图/蜂窝暂缓完整相册链路 + 后台 2h 定时归 Wave 4 K）

## ✅ 速查卡 · 收尾 Wave 1 集成完成（2026-08-27 21:45）

✅ 基线编译修复 39734fe（UTS 5.15 全量编译七处存量错误：upload_protocol/uploader/event_ops/play/event_sync/sync_client/record.uvue——增量编译 warm cache 掩盖教训）+ 八分支集成（B3 list_objects·HMAC·COS 直连 / B1 孤儿扫描 12 测试 / B2 time_suspect·export·copy_library / C1 压测报告 / C2 文案库 40 条池 / C3 隐私·归档·harness / A1 画像管理页 / A2 设置页·导出·契约 hub）+ 接线 617028c（export router，OpenAPI 47 路径）｜pytest 707 passed + 9 页面全量编译；真机 nova 11 启动/画像管理页/设置页可达｜设计来源：docs/parallel-dev-收尾/01-12 任务卡
- 遗留：A3（时间存疑+纠错提示 UI）与 D1（真机 7 清单）未开工（次日补集成，见下条）；压测 P0 未修复（后续 6e7c6d7 修复）；旧队列照片 upload/init 422（旧测试数据，新上传 api_smoke 验证正常）；设置页截图与导出闭环待用户目检
## ✅ 速查卡 · 收尾 Wave1 A3/D1 补集成完成（2026-08-27 23:59）

✅ wrap1-agentA3（merge d45898d：SuspectBadge 角标组件 + index.uvue 日卡片/待确认卡接入 + record.uvue 连续纠错弹层接线 + text_recorder.ts 本地计数 + timeline.ts 最小承接 time_suspect——A3 偏差经 INT 裁决采信：类字段默认 false 不改构造签名/FIELD_TIME_SUSPECT 常量只读引用）+ wrap1-agentD1（merge 6aea242：真机补验 7 清单 + README 前置总表 P1–P11 + adb_helpers.ps1，+930 行）｜门禁 G1-G5 全过（pytest 712 passed / --cleanCache 198 class 编译 / OpenAPI 47 路径零消失）；治理文档 19 份入库；A3 模拟器 E2E 全链路（角标两态+D2/D4 弹层+纠错清零，logcat+UI 树双证据，状态机镜像测试 9/9）｜设计来源：docs/parallel-dev-收尾/（A3/D1 任务卡 + 18 号契约）
- 遗留：nova 11 真机冒烟归 Wave 3（checklist_06）；D4 弹层"确认"后无自定义分类管理页（18 号契约只定义弹层）→ 当前 toast"即将上线"，页面需求待产品拍板；dismissCorrectionPrompt()（取消=不再提示）hook 已就绪未接线，待产品决策（09-01 定性 U3 悬置待重拍）

## ✅ 速查卡 · 收尾 Wave 4a 收口登记（2026-08-28）——代码侧记录闭环

✅ 交付 08_收尾波次完成汇报（4a 骨架版，◉ 完整 §0/§1.1/§1.3/§1.4 + ○ 真机占位待 4b；铁律：无 nova 11 实测不宣称 A 级）｜代码侧链条：编译修复 39734fe → 十分支集成（5e1463b B3/794deae B1/d119444 B2/6bf945f C1/5396b1e C2/98857df C3/d97999b A1/6e2bbd0 A2 + 补轮 d45898d A3/6aea242 D1）→ 接线 617028c → P0-2 性能修复 6e7c6d7（DB 池耗尽转 503/搜索并发转 429+Retry-After/模型加载健壮性）｜新页面收口：画像管理 US-40/41、设置页+导出 US-42、时间存疑 US-12、纠错弹层 US-25；后端契约 /api/v1/export+time_suspect（47 路径零消失）｜资产：orphan_scan.py/文案库 docs/copy_library//隐私政策+部署就绪包/负样本重校 harness/压测报告/内测包构建配置清单 20 号｜门禁 712 passed+全绿；任务卡状态列收口；按用户确认 4a 不 commit 不 push（后随收口落库）｜设计来源：docs/parallel-dev-收尾/16/21/22（4a/4b 归档卡）
- 4b 待填空位（22 号）：§1.2 证据升级表 / §1.5 快照真机数字 / feature_list 真机 A 级 evidence / 30s 计时门禁判定（已由 08 终版填写）

## 收尾 Wave 3 真机补验——清单 01 通过（2026-08-28 01:06-02:53）

- **清单 01（蜂窝链路+同步横幅，US-48/46/47）✅ 通过**：四步全过——①WiFi 10 张全链 done（contents+10、taken_at=EXIF 真值 08-22）②蜂窝 20 张注入 contents 增量 0（`蜂窝网络：只传缩略图+元数据`/`蜂窝/离线暂缓`日志在场，held 累积）③横幅手动"立即上传原图" +20（双次点击幂等无重复，队列清零横幅消失）④断网 1 张暂缓→WiFi 恢复钩子零点击自动补传（`WiFi 恢复，自动补传暂缓原图（held=1 failed=0）`），终态 34/34 done、0 永久 failed（强于预设 21 条口径——基线含 3 条 wave 前遗留）
- **当场修复三缺陷（commit 00a9b08，含 4 条 lessons + 新回归测试）**：D-01 客户端 upload init 422（幂等键含设备路径非法字符→sanitizeKeyId；证伪 Wave2"旧测试数据"误诊，影响全量照片+语音上传）/ D-02 enqueue_unique 迁移丢任务实参（9f0b2f4 回归，8 调用点，管线自 08-27 静默断链）/ D-03 分片上传路径缺 EXIF 权威回填（下沉 services/exif.py 子 IFD 优先 + 管线单点回填）
- **新遗留缺陷登记**：D-04 端侧 L1 卡日期不随服务端 EXIF 回填（清单 04 定性）/ D-05 横幅 emits 无宿主监听→手动补传照片不补端聚合（云侧 L2 兜底实证：1409c71a start_time=2026-08-22 08:00 EXIF 真值出卡；drain 失败路径 held/failed 双登记无去重）——修复移交 Wave4
- **证据**：`scripts/realdevice/evidence/ck01_step1_*.log` + `ck01_step2_*.log` + `ck01_step34_*.log` + 截图×6（1a/2a/3a/3b/4a/4b）+ 注入 manifest；清单记录表已回填（checklist_01 §7）；跟踪表 19 §4 缺陷单/§5 环境事件同步登记
- **环境/通道事实**（跟踪表 §5 全文）：RQ worker 此前从未运行（D-02 静默一天的土壤）+ Windows embeddable python ._pth 忽略 PYTHONPATH/cwd + with_scheduler Windows 崩（dev 用无 scheduler work()）+ [yishu] 日志只进 HBuilderX 会话不进 logcat（GrabAppLog 通道废弃，改会话落盘）+ MediaStore 同路径行复用扩到"历史用过目录名"（w3a-d 全新前缀规避）+ 每轮 launch 循环必丢 adb reverse（协调者固定补）
- 07 报告升级影响：§8.1④ 蜂窝/横幅/断网项 待真机 → **A 级（nova 11 实测）**；30s 门禁（§7.1）不动，归清单 03
- 下一清单：02 录音中断恢复（需第二设备呼入或闹钟抢占，P6 用户协同）

## 收尾 Wave 3 真机补验·全波终局（2026-08-28 18:00 · 7 清单全达终态）

- **记分板**：01 ✅ 34/34 全链（凌晨，详见上节）｜ 02 ❌ 中断恢复（闹钟/相机两路抢麦均不触发 onInterruptionBegin——D-06；来电待补 P6）｜ 03 ✅ **30s 门禁真机过线：首批 6.0s ≤30s**（50 张全量 61.2s）｜ 04 ✅ L2 真实 qwen 双独立轮铁证（标题非确定性+窗口真值+50/50 无错并），L3 数据不满足待补 ｜ 05 🟡 转写 **A 级**（4/4 语义命中，同音错=真 ASR）+ 情绪**实况 A**（真基座录 UI 直显「难过」conf 0.840/sensevoice_local；S1 平静 0.830 ✓、S2 开心漏报 0.496 待 C 批校准）+ guardrail 真通道 ｜ 06 🟡 四度编译+装包启动全成（onLaunch 3.5-5.3s）、FATAL 0 命中；①②中文 IME adb 注入不可=工装限制转人工 ｜ 07 🟡 **云打包链路 A 级全通**（真 AppID `__UNI__2650A2A`→pack 18.2s+排队 9min→APK 23.6MB/SHA256 存证→纯净模式拦装[环境]→`--playground custom` 真基座 17:43:40 启动+**sync pull 30 changes 端云直连**）
- **本波挖出的产品级新缺陷（移交 4b，按修复批次）**：
  - **批次1 原生能力对（07 判死，正式包同样中招）**：D-18 WorkManager 探测恒 false（`getResource('.class')` 在 Android 永 null——dex 尸检证明类全在包里，B5d 后台唤醒/周期/退避全废只靠 setInterval 假活）；D-19 DataSyncService 无 manifest 注册 + FOREGROUND_SERVICE 权限缺失（FGS 保活任何基座必死，"标准基座自动回退"注释掩盖全基座失效）
  - **批次2 语音链**：D-16 情绪三层默认值把"未测出"伪造为"平静"（notify 门控永不触发，老人场景高危）；D-07 短录音音频不落 COS→管线 AUDIO_NOT_FOUND 全判死（05 轮 5 连复现）；D-08 转写失败即弃段（02）
  - **批次3 模型/数据**：S2 开心类声学漏报校准（样本已留 ck05_emotion_replay jsonl）；D-06 中断回调机型适配；D-12/D-13 已关单，D-14（离线丢传永久丢失）D-15（L1 title_source 语义）在列
  - 完整 19 单台账见 tracker 19 §4（D-01~D-16、D-18、D-19、D-21；D-17 未启用，D-20 系补验修复单 f726942 不入表）
- **环境事故与修复（诚实披露）**：本轮曾为补装 SenseVoice 依赖搞挂全局 python（pip 文件锁半卸载态+resolver 回溯死循环 ~25min），已完整恢复（numpy2.5.2/scipy1.18/librosa/funasr-onnx/modelscope 全链，SenseVoice 模型 D 盘缓存），过程 3 条 lessons 登记；服务中断 15:05→15:38 期间的设备上传靠端侧队列自愈（B4 韧性意外加分）。HBuilderX 每次 GUI/打包操作互杀 adb reverse（本日 11 次），固定由协调者重建
- **4a 收口动作**：auth.ts 已还原 dev-client（编译复验中）；tracker 19/lessons/本条随收口 commit 落库；progress/feature_list 真机 A 级登记完成即 4b 解锁；设备测试目录 4a 清理（云端测试数据留 4b 复验用，随后再清）


## 收尾 Wave 完成（2026-08-28 4b 终版）——全部收口，宣布收尾波次完成

✅ 收官快照（补验前时点值）：功能代码 ~90%（代码侧缺口清零）/ 内测可达度 60–70% / 用户故事 ✅41/🟡12/❌0（A 级 27）/ 性能门禁 10/2/6 / 30s 门禁 🟡→✅（实测 6.0s≤30s）；真机 7 清单 01✅（US-46/47/48→A）03✅ 04✅（US-06/07→A）、02❌（D-06）、05🟡（US-17/18/19→A，S2 待校准）、06🟡、07🟡（云打包链路 A+D-18/D-19）；交付 08 终版 + feature_list 真机 A 级 evidence（f5c0c59）+ 状态列全目录收口｜设计来源：docs/parallel-dev-收尾/22 + 08 文档
- 缺陷移交 4b 修复批次（批次1 D-18/D-19 / 批次2 D-16/D-07/D-08 / 批次3 S2 校准+D-06 机型适配）——详见上节「收尾 Wave 3 真机补验·全波终局」与 tracker 19 §4（**多数至今未进 develop，见执行计划 §1 悬账**）
- 遗留（等待团队，映射 07 §8.1）：① 产品部 B/C/D 真值 + A 批负样本 + E/F/G 排期 + 正式文案库 ② 运营/合规 三申请 + 隐私政策签字 ③ 负责人 企微/微信/短信/uni-push + 内测包 M1/M4/M6 ④ AI 远期待办 00 §7 F1–F7（F1 性能复测优先）

> **[2026-08-29 整饬勘误]** 上条（收尾 Wave 完成 4b 终版）为补验前时点快照（✅41/🟡12、A 级 27）：随后补验 US-42（D-20 修复 f726942）与 US-12/25/40/41（6a7f0f9，cbc1751 同步 08/AGENTS）🟡→✅、A 级→**32**。现行唯一口径 = AGENTS.md「当前状态」节。

## ✅ 速查卡 · 2026-08-29 · harness 台账整饬（进度/说法/决策统一 + 错误经验汇编）

✅ 新建 docs/决策台账.md（§0 术语消歧 + §1-3 基线后拍板 30+ + §5 待拍板登记簿）+ docs/lessons-主题索引.md（131 条归 10 根因族）+ AGENTS.md 状态节刷新+五处同步纪律 + lessons 环境陷阱区补录 24-33 + session-handoff.md 重写 + feature_list.json/init.sh 口径统一；快速门禁 EXIT=0｜设计来源：用户整饬指令（五项债务清单：数字漂移/Wave 4 双义/handoff 滞留/决策无登记簿）
- 事故与自纠（诚实记录，lessons 族11）：lessons.py add 表头指针行触发「重建」分支毁台账 1199→28 行（HEAD~1 恢复+add() 改不销毁三分支）；edit 工具 CRLF 毁 init.sh 可执行性（二进制还原 LF+新建 .gitattributes）
- 授权销项（用户拍板「过时文档/空旧文件夹一律删」）：08/02 全表同步终值、删 4 份孤立执行类文档（引用核查后）、拔除 .wt 13 个旧 worktree+清空目录 464 个、docs/README 索引二轮更新


## 2026-08-29 04:3x · 4b 执行计划制定 + P-0 拍板闭环 + P-1 隔离工作区建成

- **产出**：`docs/4b修复批次执行计划_20260829.md`——tracker19 移交单中 **12 张"你+我"可修**（D-18/19/16/07/08/10/14/05/21/12/09 遗留/D-15）+ O-1/O-2 只读诊断，波次=P-0 拍板→P-1 worktree→P-2 诊断→R1 纯代码（11 项，队列域固定序 D-14→05→08）→R2 云打包+真机复验（2 轮打包预留）→R3 收口；关键路径=D-18/D-19→R2（正式包判死项解除）；S2/凭证/合规/文案库本体=团队阻塞不排。
- **P-0 拍板（用户答复）**：①D-15=**改标 'device'** ②取消弹窗=**永久不再提示**（接 dismissCorrectionPrompt hook）③散单=**并批次2** ⑤O-1=**只读诊断先行，动环境等通知**。
- **④D-06 调研定案（用户指定方向）**：无需第二设备——等价复现三级：相机抢麦脚本（`evidence/ck02_grab_trigger` 08-28 彩排过，FIRE/TAP/RELEASE 全自动）+ `am start -a android.intent.action.CALL -d tel:<短号>` 去电模拟（nova 11 有卡，Telecom 抢占与来电同源）+ 看门狗单测；定性=Android《共享音频输入》平台政策（ck02_external_corroboration 官方文档摘录），watchdog+显式标注即正解；真来电降为可选加测。
- **回填**：决策台账 §1.6 ✅并批 / 新增 §1.8 D-06 等价路径 / §5.3·§5.4 销项（待拍板 5→3）；tracker19 D-15 行→"已拍板待修"；计划文档五处 ✅。
- **P-1**：`.wt/fix4b` worktree（分支 fix/4b @ e80176f）+ backend/.env 拷贝 + models 就位（junction）——R1 全程在 worktree 内，主工作区（他窗 164 文件）零触碰；R2 云打包亦在 worktree 出包，防他窗未提交改动进包。
- **文案库基调拍板（用户连答三项）**：①基调维持「温和克制」②禁止主动提及 10 项照单通过 ③现有默认库升格**内测正式基线 v1** → 台账 §5.5 销项（待拍板 3→2，仅剩部署就绪包+目标页）、§3.3 刷新、AGENTS US-21 卡点改「仅 D-16」；validate_copy_library 无需改（拍板即现状定稿）。

## 2026-08-29 14:0x · R1-a/R1-c 落地 + P-2 诊断收编（第三窗发现与编译门挂起）

- **R1-a（D-18/D-19）代码落地 fix/4b `8cb15b4`**：探测改 nativeResources 标记资产（AssetManager.list 免异常）；FGS service+权限迁**工程根 client/AndroidManifest.xml**（真根因：云打包不合并 UTS 插件内 manifest，ask.dcloud 214927 实证+插件内双 manifest 加教训注释）。**伴生抓获**：`.gitignore:121` 通配 `AndroidManifest.xml` 吞工程根真源（`!!` 实测；疑即 08-28 Agent K 走位之谜成因）→ 豁免三连+check-ignore 复验。修复过程自伤一次：dedupe 脚本把 .gitignore 提交成 9 行（.env 忽略全丢）——commit stat 自审拦截，母版重建+amend，lessons×4 登记在案。
- **R1-c（D-16）代码落地 fix/4b `f1f8a3c`**：三层默认值拆穿（未测得=None 贯穿 models/backends/schema；EMO_UNKNOWN→None；mock 不伪造；笑声提升兼容 None；端侧 null→'' chip 自然隐藏+主导情绪空提示守卫；契约口径 emotion 可空）。**验证**：test_asr 47 + emotion_consume + notify + pipeline 合计 **89 全绿**（pytest，worktree 内）。lint E501 一拦一修（ids 折行）过闸。
- **基线编译真相（lesson 已录）**：`--cleanCache` 冷编译暴露 **develop 干净基线在 HBuilderX 5.24 下编不过**（upload_protocol/uploader 等 `.then` 返回类型推断错误群发）——此前所有「编译通过」皆跑在含修复的脏工作区。他窗旧脏（08-27/28，132 文件）正是这批迁移修复；R1-a 连带做了两枚**同形热修**（merge 时以他窗最终版为准）。**客户端编译门自此挂起，等他窗 5.24 迁移提交**——已列入协调请求。
- **第三活跃窗发现**：`.wt/wrap1-agentA2-ui-restore`（分支 18 分钟前仍提交，`fix(uts) 移除 java.lang.Class 导入`）——与我修 **D-18 同一插件文件**、且其旧版仍含恒 false 探测与 Class.forName 群（5.24 迁移未决）。两窗并撞一单，归谁待用户裁定；我侧 marker 重写在其旧基线之上，merge 冲突可控但须表态。
- **P-2 收编**：O-1 改判（漂移证伪→疑外部终止/内存压力，1.6GB 空闲实测在案）；O-2 坐实→**tracker19 D-22 新单**（缺陷台账 19→20 单，AGENTS/台账 §5.7 并批待拍板同步）；tracker19 §5 补上缺失的 O-2 行（原「唯一来源」竟无此行，记账债+1）。US-25 现 ✅A 与 D-22 现象矛盾——R2 须重断（已写入 §5.7）。
- **纪律执行**：全程 pathspec 提交零触碰他窗脏文件；主仓脏文档=本批记账+前批拍板文案（一并入库）；无 push；scratch 暂存 .cowork-temp 波尾清理。

## 2026-08-29 15:0x · 拍板三连 + R1-d 后端半收官 + 企微可信 IP/凭证事件

- **拍板三连（用户，ask_user_question 全选推荐）**：①**客户端 UTS 5.24 迁移归第三窗**——fix/4b 让位客户端域，全部客户端半冻结待 rebase；②**D-22 并批批次2** 确认（§5.7 销项，待拍板回到 2 项）；③**D-09 遗留单腿暴露=登录态 GET /api/v1/asr/channels**（G2 最小 healthz 纪律不破）。登记台账 §1.9。
- **R1-d 落地三枚（fix/4b）**：`81424fb` D-22 后端半（degraded 标记+active 回写 content_class+ArbitrateRequest 契约字段+测试常量向量盲区→hash 派生+degraded/回写双新用例）；`6f43e87` D-15（sync 改标 'device'，schemas/sql 注释同步）；`9922e4a` D-09 遗留 channels 端点（401 反证默认登录态+泄漏负断言）。**91 测试全绿**（correction/classify/asr/event_sync/event_ops）。门禁插曲：UP012 一拦一修+lessons 登记。
- **企微事件（负责人→用户→我）**：可信 IP=调用方出口 IP——实测本机 `61.171.241.17`（手机电信流量 CGNAT，会漂；校园网必变，换网即 `curl ip.sb` 报新 IP 可多配）。凭证 5 项：CORP_ID/TOKEN/AES_KEY 就绪，APPID/SECRET 待打包——US-31/32/33 卡点性质缩为「等打包+M1 服务器」（台账 §6/handoff 已登记 614a4df）。
- **协作通知**：用户另派一 agent 做 DASHSCOPE 后端补充任务（独立分支）——已提醒避开 `api/asr.py`/`services/external/asr/`/`docs/openapi.json`（asr 域是我 R1 主战场；契约再生成归 R3 统一）。若其提交与 9922e4a channels 冲突，以契约增量合并为准。
- **R1 剩余 = 全部冻结项**，等待第三窗迁移提交 → rebase → 统一编译 → R2 真机波。
## ✅ 速查卡 · 2026-08-29 14:3x · 百炼真实链路加固 + 验证矩阵（feat/dashscope-backend-hardening，已 merge develop @ 5ed7c5c）

✅ 两处加固（08-28 真实评测报告实证反推）：llm_ops/rerank.py 解析三级兜底（标准解析→逐块正则打捞→_norm_ans 中英文布尔归一，根治 bool("false")==True 静默换序）+ rag/image.py VL 重试耗尽→过期缓存兜底（空 caption 不覆写缓存位）｜scripts/check_dashscope_matrix.py 9 链路真实矩阵：双通道（Infisical 注入/.env 直读）各 9/9 pass——rewrite/route/rerank 4/4 置顶 0.73-2.25s/guard chat+managed/fail_closed 拒发/Qwen3-VL 3.2-4.2s/caption 缓存兜底/event_merge conf 0.85；零 403 workspace 复发｜默认套件 664 passed｜设计来源：OPS-SECRETS「拿 Key 零代码切换」链路（证据 docs/百炼真实链路验证与加固_20260829.md）
- 遗留登记（不擅改默认值）：rerank 默认开与真实档 P95<3s 的张力→GPU/异步策略评审再拍板；fun-asr 模型开通态+WER 基线属他窗 asr 域；answer_quality「真实生成答案」接线为下一候选

## ✅ 速查卡 · 2026-08-29 15:5x · DASHSCOPE 补充任务验收合入 + wrap1 迁移窗侦察

✅ feat/dashscope-backend-hardening 验收并 merge develop @ 5ed7c5c：F5 百炼两处加固 + 9 链路真实矩阵（双路径 9/9）+ 默认套件 664 绿；独立复跑 test_image_search+test_rag 34 passed；文件域纪律良好（未碰 asr 域/openapi.json）；append 冲突双保留解冲；rag/image.py 旧脏抢救至 .cowork-temp/salvage patch｜wrap1-agentA2-ui-restore 侦察（efb183d，未合）：5.24 迁移实质落地（photo-watch 21 处 android 导入改 any/CSS 选择器迁移/Vapor 入口）+ 顺带 D-21 四页 scroll 修复；但 ~90MB 二进制入库+基线停在 677ea68 缺全部 R1——结论不可按现状 merge（后经整备于 09-01 合流 cea5025）｜设计来源：验收复跑证据 + 侦察报告
- fix/4b 策略：暂不再 rebase，等 wrap1 处置定局后一次到位（已执行，见 09-01 rebase 条）

## 2026-08-29 16:3x · 暗物质审计：两单「修了没入库」补落 + 主区旧脏三重备份清空

- **触发**：合入 dashscope 分支时主区唯一脏文件挡路 → 按拍板③做全量清空（salvage 快照分支 2bad295 三父含 untracked + patch + 112 文件直拷；PS 把 `stash@{0}` 花括号吞了致 stash 假 drop，SHA 从 drop 日志复活——教训已登记）。
- **审出**：①**D-02/D-03 修复从未提交**——committed develop 里 8 个 enqueue key-only 调用点带活雷（净基线照片管线 worker 必 TypeError），D-03 的 exif.py 全新文件压根不在 git，当年「真机复验 ✅」全跑在脏树上；②**文案库 v1**（08-29 拍板引用的 docs/copy_library/ + service + notify 接线）同样零入库。
- **补落 fix/4b 三枚**：8a0b27a（exif.py+pipeline+photo_content+register+test_pipeline，24 绿）→ 7589775（文案库五件+validate 校验器+notify 纯回退接线，7/7 绿）→ acce7ef（contents+wechat 收全 8/8 调用点+真值源合一，26 绿）。分支现 @ acce7ef。
- **其他**：dashscope 分支验收并 merge（5ed7c5c，双路径 9/9+复跑 34 绿）；evidence/「证据留本地」铁律 .gitignore 恢复入库；主区 `import app.main` 冒烟 55 路由 OK；内存告警 0.65GB（暂停重活）。


## ✅ 速查卡 · 2026-09-01 · W10 峰宝九条验机反馈全落地（合流 cea5025 入 develop）

✅ 九条全落地（对照表与差异降级登记 _diff_ledger.md §W10.4）：网络异常双根因修正（多版本 adb 互杀灭 reverse + monkey 拉活≠重启网络栈不复位；deploy_one.sh step2/3 顺序反转 reverse 先于启动）｜ai.uvue 全量重写 ~640 行（contract-first mock 契约 POST /api/v1/chat/messages→{reply}，kind=bubble/plain+chips/cards/confirm/typing 五形态族 seed 8 条+onSend 本地闭环+附件面板浮层；USE_MOCK_CHAT=true 显式登记）｜画像管理页（TabBar 组件接入/页头 44→60px/emoji→SVG 三枚/seed 三条敏感话题 GET 复核）｜账号与安全页删「数据导出」「存储空间」两行+SVG｜uvue 编译两枚新坑沉淀（type 字面量构造 MemCard/函数默认参数=[]，沉淀 ardot-to-uvue-css-restore）｜画布同步三板+终审通过（画布坑三枚沉淀 ardot-canvas-pitfalls）｜推包三轮收口：fOeJLH 轮询版三步全绿 1m57s｜设计来源：uvue_gen/*_canvas.json（ai/ai_reply/portrait_manage/account_security）+ 峰宝九条验机记录 + 拍板 A（复盘语音贴底 MessageDetailSheet）
- 遗留：四份画布快照（ai/ai_reply/portrait_manage/account_security）下会话开工前按 W9 重导；**ai.uvue 整页 mock 未接真链路（W5 mock 治理批，见执行计划 §1.1）**

## ✅ 速查卡 · 2026-09-01 15:5x · 重估与放行：wrap1 合流波主账追平（A 批）+ fix/4b rebase（B 批）

✅ A 批主账追平（用户放行）：全量侦察确认 08-30~09-01 跨窗活动（08-31 全页面系统审查 33 gap / 媒体票据 Valet Key 主区 8 文件 / 峰宝九条+W10.4 全量入库），**17 枚经 cea5025 跨日 merge 进 develop——5.24 迁移正式落地**（utils 21 文件 .ts→.uts/Vapor 启用/10 页零错零警+峰宝九条验机验收），origin 已同步；旧「客户端冻结待迁移」前提解除；待拍板 2→3 项（§5.8 AI mock 归宿）；审计报告抢救入库 docs/audit_20260831_*
✅ B 批（同日 17:26）：fix/4b rebase 8/8 成功（热修两枚按拍板让位丢弃零残留/record.uvue 守卫 graft 进 RecordSheet/.gitignore 豁免与工程根 manifest 幸存 check-ignore 实测；备份 fix4b-pre-rebase@acce7ef）+ 受影响后端 9 套件 138 全绿 + 统一冷编译 12 页一次过 ready 105s（唯一 WARNING backdrop-filter=wrap1 画布保留项）；fix/4b 现 @ d09f639｜设计来源：用户放行 A+B 拍板（⚠️ fix/4b 修复至今未进 develop，见执行计划 §1 悬账）

## 2026-09-01 19:0x · R1 尾段落地五枚 + 云打包发车 + 暗物质第三例（U3）

## 2026-09-01 15:5x · 重估与放行：wrap1 合流波主账追平（A 批）

- **触发**：用户令「重读 git/代码/台账，重判形势」→ 全量侦察发现 08-30~09-01 跨窗活动井喷：08-31 全页面系统审查（33 gap 静默吞/detail overlay 缺层）、媒体票据 Valet Key 新域（主区 8 文件在途）、09-01 峰宝九条验机+W10.4 全量入库，**17 枚经 cea5025 跨日 merge 进 develop——5.24 迁移正式落地**（utils 21 .ts→.uts/Vapor/零错零警），origin 已同步。
- **重估结论**：旧「客户端冻结待迁移」前提解除；主账（AGENTS/台账/handoff/tracker19）滞后 3 天空窗，本批追平（§1.11/O-4/D-21 入库状态/待拍板 2→3 项 §5.8 AI mock 归宿）；审计报告抢救入库 `docs/audit_20260831_*`；「20 单」数不变（AI mock 非缺陷入待拍板）。
- **用户放行 A+B**：A=本批；B=fix/4b rebase + 统一冷编译复验。
- **B 批战果（同日 17:26）**：rebase **8/8 成功**（热修两枚按拍板让位丢弃零残留/record.uvue 守卫随其拆迁 graft 进 RecordSheet 新结构/.gitignore 豁免与工程根 manifest 幸存 check-ignore 实测/contents.py 双方改动 auto-heal；备份 fix4b-pre-rebase@acce7ef）。受影响后端 9 套件 **138 全绿**（中途 12 败=机器重启致 Docker Desktop 未跑、yishu-redis/yishu-qdrant 随眠——拉起容器即愈，非代码问题）。**统一冷编译一次通过：12 页面编译成功 ready 105s**（唯一 WARNING backdrop-filter=wrap1 画布保留项）。fix/4b 现 @ d09f639，R1 冻结清单全线解冻，R2 真机波就绪。

## 2026-09-01 19:0x · R1 尾段落地五枚 + 云打包发车 + 暗物质第三例（U3）

- **rebase 后解冻清单实施完毕（fix/4b 新增五枚）**：`23e8604` D-22 客户端半（意图先流+仲裁纯参考，16 绿+编译过）→ `97eb795` D-07/D-08 语音链（短录音带音频入库+250s 分流黑洞修复+超时伸缩+失败段持久队列，test_pipeline 25 绿）→ `2a0194b` D-10/D-12（parseBody 安全解析+回退链 warn）→ `381a210` D-05/D-14（聚合共口+四路同源+双队列去重）。tracker §4 七行状态同步。
- **worktree 事故与自愈**：主仓 `.git/worktrees/` 被清理 Agent 误注销（三 worktree 全掉注册，分支/文件零损失）——fix4b 重建注册+`.env` 回迁+**无缓存全量冷编译两次通过**；wrap1 worktree 旧目录原样保留（其窗在途 uvue_gen 清理现场），dashscope worktree 已合流无需重建。禁碰清单已重申。
- **🌑 暗物质第三例（O-5）**：`dismissCorrectionPrompt` 及 D4 弹窗整条特性从未提交（只活在 stash 树），台账 5.3「hook 已就绪」前提崩塌——**U3 悬置待重拍（A 回炉移植/B 二期/C R2 后评）**。
- **R2 云打包已发车**（后台，Vapor 自定义基座，参数含 `--project` 绝对路径新规）；包出→aapt 尸检（D-19 service 注册）→真机装基座（先查纯净模式）→D-18/19 日志复验→纠错/语音/断网重传真机电池。内存 4GB 档，HBuilderX 独占已协调。

## ✅ 速查卡 · 2026-09-11 02:47 · 工单 B 段收口：两插件接入原生管线 + bg-tasks 依赖切 maven（commit 698881d）

✅ **工单 B 段（`docs/工单_UTS插件修复_20260911.md`）代码侧与出包侧全绿**：develop @ `698881d`（23 files changed, 204+/71-，12 jar deleted）｜云打包**一次过**（02:38:41→02:42:55，4 分 14 秒 → `client/unpackage/debug/android_debug_vapor.apk` 32,585,173 B）｜**B3 六探针 APK 全 dex 6/6 全 True**（yishuPhotoWatch / DataSyncService / uni-UNIYISHU001 / BgTaskManager / yishuRecorder / RecorderController）｜**运行期闭包全绿**：WorkManagerImpl + WorkManagerInitializer + `androidx/room` + `androidx/sqlite` + `androidx/startup` 全在包（jar 通路缺的就是后三项）｜**合并后 manifest 实证**：`androidx.startup.InitializationProvider` + `androidx.work.WorkManagerInitializer` + `/uts.sdk.modules.yishuPhotoWatch.DataSyncService`（与 dex 实包逐字一致）+ authority `com.yishu.guanghua.androidx-startup`（provider 真被合并）+ FGS 权限 + work 五组件 + Room 服务｜**根因消除式通过**：切 maven 前 `:app:checkReleaseDuplicateClasses` 报 2688 条重复类直接失败，删 12 手工 jar 后零重复类一次过（非参数绕过）
- **转正三件**：① 手工 `libs/*.jar` 堆被判定为**结构性错误方案**——`*-classes.jar` 无 AndroidManifest ⇒ startup 组件不参与合并、WorkManager 永不自动初始化；无传递闭包 ⇒ 零 Room 而 WorkDatabase 引用其 5 处 ⇒ 运行期必崩；而 `Class.forName` 探针仍返回 true ⇒ **探针假通过**。现已全删并改 `config.json` 声明 `androidx.work:work-runtime:2.9.1`。② UTS 剪枝规则实锤：未 `export` 且无引用的 class 整体不编译（`DataSyncService` 连 Kotlin 中间产物都不生成）。③ 插件根代理不转发 `interface.uts` 再导出符号 ⇒ 定「行为走根 import、数据类走声明家」分配法。
- **环境修复两件（工作区外，已备份可逆）**：`~/.gradle` 发行版 `gradle-base-ide-plugins-8.13.jar` 原为 **0 字节**（本地 maven 快验跑不起来的真因），从官方 zip 抽出补齐（0→15,200 B）｜`~/.gradle/gradle.properties` 代理指向 **127.0.0.1:7890 死端口**（Gradle 把它报成 `Plugin com.android.application was not found`，症状与真因不同层），改直连后本地「三方依赖更新完成 + 编译成功」
- **教训登记三条**（`docs/lessons.md`，commit 698881d）：手工 classes-jar 探针假通过｜uni_modules 禁用 libs jar 堆叠（重复类 + 缺 manifest 合并）｜gradle 报「插件找不到」先测代理端口
- **遗留（未闭环）**：**B4 关单 ❌** —— D-18/D-19 待真机行为验（照片拍完杀 App 后台同步是否续跑、`isWorkManagerAvailable()` 真值）。⚠️ 工单 B4「销 `docs/远期待办总账.md` 条目」前提不成立，D-18/D-19 实际登记在 tracker 19 §4 + `docs/4b_R2_出包卡点与D19根因诊断_20260901.md` + lessons 第 29 条，关单时改销这三处。台账权威 = `_diff_ledger.md` §PP/§PP-处置/§PP-终验。

## 2026-09-21 · 内测下发准备（阶段0-3 + E1 + C3 可完成部分）

- **结论：只差换址**。换址仅 2 处（客户端 config.uts 的 PROD_BASE_URL、服务器 deploy/.env 的 BASE_URL），清单见 deploy/ONE_SWAP.md；换完跑 deploy/scripts/preflight_pack.ps1，全绿（退出码 0）才允许打包。
- **P0 补齐（暗物质族）**：usesCleartextTraffic 在五处文档被写成"已生效"，代码里从未实现 → 已补（client/AndroidManifest.xml，含 tools:replace）。调试基座自带放行，故只在出包后暴露（现象=所有页面全空）。
- **出包前置门可执行化**：三条手敲 grep → deploy/scripts/preflight_pack.ps1（7 段检查，退出码即判据）。实测 1 FAIL，且唯一 FAIL 就是地址占位。
- C3 可完成部分落成：图标 4 档 + 启动图 3 档 + Android12 Logo 3 档（10 PNG / 441KB；schema 取证过程见 docs/图标与签名证书_20260921.md）；自有签名证书已生成（仓库外存放），证书 MD5 48:D7:6D:BA:80:AC:66:CB:5E:CD:2B:8C:BE:99:25:FC。
- 顺带修复：security.uvue 微信行「已绑定」失实 → 「未绑定」；auth.uts 畸形 200 响应由 null 强转崩溃改为优雅失败；config.uts 占位守卫泛化（特征词）。
- 更正：logout() 并非零调用，settings.uvue → security.uvue 链路早已存在。
- ⚠️ **本批全部改动仍在工作树未提交**（含 S1/S2/S3/C1/C2/C3/E1，30+ 项）。

## ✅ 速查卡 · 2026-09-24 · 易扩展/易维护重构波（逐功能域只读审计 + 结构棘轮 + 脚本清理）

✅ **先审计后执行**（用户拍板节奏）｜**B1 结构棘轮**（`6acd826`）：`scripts/audit_harness.py` 新增**轴 5 文件体积**（backend/app `*.py` ≤600 / client `*.uts|*.uvue` ≤800——存量 7 个基线冻结、**新增超阈即 CRITICAL**、存量增长 WARN）+ **轴 6 重复模式**（`deleted_at.is_(None)` 手抄总数不得上升，基线 44 处/21 文件）+ **轴 3 修镜像表假阳性**（`models/memory_agent.py` 镜像模型 0 引用属**预期**）；`scripts/review_agent.py` 新增 `structure` 检查（接提交门禁，快/全量均跑、秒级）；基线 `scripts/audit_harness_baseline.json` **只允许收缩**（每条带 reason/target）｜**B3 归属校验＝验证即达标**（`pytest backend/tests/test_authz_gate.py` → 6 passed，AST 门禁确认按 id 路由端点无漏网）｜**B6 声明漂移＝验证即达标**（`audit_harness client` → 无注释内未注册页面引用；§3.1 三则 09-23 已修 + 残余「对齐原 …」被轴 2 抑制）｜**B7 脚本卫生**（`09708d7`）：`check_schema_drift.py` 移除内联默认凭据 `postgres:admin` → `--admin-url`/`DRIFT_ADMIN_URL`（缺则 exit 2）、`backup_pg.ps1` PGBin 探测+显式报错、个人绝对路径清理｜**B4 AG8 漂移＝仅登记**（实跑 `alembic check` 取证：漂移含**破坏性** `remove_fk`/`remove_index` 与大量 TEXT↔String → 自动生成迁移会破坏约束，**待拍板 §5.9**）｜**本会话顺延（均给理由，非偷懒）**：B2 后端巨文件拆分（`api/contents.py` 902 行实为 **4 router 混居**，天然拆法＝转 `api/contents/` 子包；部分抽取不解除棘轮故收益为零；须专用验证窗口）、B5 客户端拆分（编译门 HBuilderX GUI + Docker 不可用，用户拍板顺延）｜**门禁纪律（本次新落地）**：新增门禁**必须先做负向探针自校验**——清空基线应全数命中（本次实测体积 7 条 / dup 1 条 CRITICAL），证明非空转；先例＝`audit_harness` 曾误报 44 条假死路由、本次又实测 1 条镜像假 CRITICAL，**假阳性比缺陷更危险**（会污染台账）｜**验证**：基线 `pytest -q` **848 passed 4 skipped**（82s）；`review_agent` 快/全量全绿、hook 覆盖、**未用 `--no-verify`**｜台账权威＝`docs/决策台账.md` §4.13/§5.9 + `.trae/specs/refactor-extensibility-maintainability-wave/refactor-ledger.md` §8。

## ✅ 速查卡 · 2026-09-24（第二轮）· 重构波 Phase A 深审重做 + Phase B B2/B3′/B10/B11/B12

✅ **抗断连重启 Phase A**（上轮 7 并行 subagent 全挂、仅浅层统计）→ 改**串行小批量**（每批 2 域、单域一 agent、独立报告、失败即续跑）**14 域全部完成**：产出 `audit/domain-01..14-*.md` + `audit/_PHASEA_ROLLUP.md`（**249 条 = 结构类 185 + 功能与安全缺陷 64**；P0 17/P1 111/P2 121；候审 30）；结论并入 `refactor-ledger.md` **§9**（含 §9.1 P0 清单 / §9.2 功能缺陷移交清单 / §9.3 旧条目修正 / §9.4 B2 方案 / §9.5 扩展成本 / §9.6 端云一致性）｜**旧台账 4 处被推翻**：L-11 守卫 `test_agent_schema_alignment.py` 是**幻影**（全仓+git 全历史 0 命中）、B3「验证即达标」**证伪**（`test_authz_gate.py:47` 登记名 `load_owned_capsule` ≠ 真符号 `_load_owned_capsule`＝**门禁哑条目**）、L-12 **升 P0**（令牌机制覆盖率 0%）、在途名单解除｜**Phase B 第二轮**：**B2** `contents.py` 902→`api/contents/` 子包（`__init__` **524 行**，轴5 棘轮销项 7→6；AST 比对 31/31 顶层语句一致）；**B2′** 修 B2 引发的门禁覆盖回归（`glob("*.py")`→**`rglob`**，候选 20+→**29**，新增 `test_scan_covers_subpackages`）；**B3′** `deps.load_owned_entity` 泛化 + 三 helper 委托 + 新增 `test_ownership_loaders_all_exist`；**B10** `review_agent` 新增 **`audit_axes`**（轴 1–4 此前**零自动门禁**）+ CI `audit_harness all` 阻断式 + 重复模式 per_file 双 gate + 镜像豁免收窄 + 体积阈值由基线驱动（负向探针证明非空转）；**B12** **D13-1 恒绿假门禁退役**（CI client tsc 步骤 `continue-on-error` + 末尾无条件 `exit 0`、`client/tsconfig*.json` 不存在、tsc 不认 `.uts`）→ 阻断式 `audit_harness client`；**B11** 安全子集（D04-17/D13-28/D13-14/D14-2）｜**验证**：全量 `pytest backend/tests` → **850 passed / 4 skipped**（较基线 848 = 新增 2 条门禁自检，零回归）；`audit_harness all` 无 CRITICAL；`openapi` 67/67 对齐｜**未完成（显式登记，未以未验证冒充完成）**：**B9** 端口/边界收口、**B10-b** 门禁缺口补强（D04-15 夹具无鉴别力 / D11-2 / D12-9）、**B11 残余** 7 项、**B12 剩余**（D13-3 实跑即红→先补模板）、**B5**（编译门不可用顺延）｜**待拍板**：§5.10 三项（64 条功能缺陷归属波次 / B9 排期 / schema.sql vs ORM 权威）｜教训登记 2 条（幻影守卫、门禁哑条目）｜台账权威＝`docs/决策台账.md` §4.14/§5.10 + `refactor-ledger.md` §8.1/§8.2/§9.7。

## ⚠️ 环境事件 · 2026-09-24 · Docker Desktop 未运行 ⇒ Qdrant 类测试不可用

- 现象：`review_agent --full` 的 **tests 段失败**：`backend/tests` 全量 = **841 passed / 13 failed / 4 skipped**（耗时 246s，正常约 77s）。13 项失败**全部**为 `qdrant_client.http.exceptions.ResponseHandlingException: timed out` + 搜索类断言未命中（`test_correction.py`×9、`test_pipeline.py`×2、`test_search.py`×1、`test_data_chains_12.py`×1）。
- 根因：`docker ps` → `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`；`Get-Process 'Docker Desktop'` 未运行。即 **AGENTS「已知环境项」所述：测试依赖 Docker Desktop（yishu-redis / yishu-qdrant 容器，机器重启即眠）**。
- 处置：已尝试 `Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"` 并等待 90s×2 → 引擎管道仍未就绪（一度返回 500 Initializing）。**非代码问题**；下一会话须先起 Docker Desktop 再跑全量。
- 影响面隔离：本次改动面＝`core/errors.py`（补登记 4 枚）+ `tests/test_error_registry.py`（门禁扩展）+ `scripts/audit_harness.py`（轴 2 反向对拍），**不触碰任何 Qdrant/检索代码**；改动面定向验证 `pytest test_error_registry + test_ba2_capsule` → **14 passed**；`audit_harness all` → 无 CRITICAL。
- 备注：同一日内**首次** `pytest backend/tests` 曾 **850 passed / 4 skipped 全绿**（77s），随后 Docker 熄火 → 证明失败非本次改动引入。

## ✅ 速查卡 · 2026-09-24（第三轮）· 门禁正确性收口（B10-b / B10-c / B10-d / D13-3）

✅ 均为**纯本地可验证**的门禁巩固（Docker/Qdrant 不可用期间的可推进面）：
- **B10-b**（`5690f99`）：**D11-2** 错误码 AST 门禁跨模块盲区修复（旧实现 `capsules.py → []` 静默丢弃，新实现 `→ CAPSULE_001..004`）＋ **D11-1（P0）闭环**（`core/errors.py` 补登记 4 枚，http 与 raise 逐条一致 422/404/409/409）＋ **D12-9** 轴 2 补 `pages.json → 物理文件` 反向对拍（`uvue_gen/` 判定不纳入，理由入 docstring）。
- **D13-3**（`8555351`）：`check_env_template.py` 从「唯一判据但零门禁调用」变成**真门禁**——模板 §7 补齐 `AGENT_SERVICE_*`（TOKEN 守"必填不留空值"纪律保持注释），`review_agent` 新增 `env_template` 阻断式检查 + CI 独立步骤；反向探针证红。
- **B10-c**（`b980ac0`）：**D11-5 反向棘轮**——`registered − raised = 恰好 3 枚`（67/64），新增 `test_no_new_dead_error_codes`（**双向**：新增死登记 → 红；基线项销项未移除 → 也红）＋ `DEAD_CODE_BASELINE`；内存级负向探针证明非空转（未改任何业务文件）。另 **D07-13 改判为非缺陷**（`validate()` 仅测试调用 ⇒ 测试期契约断言，非硬编码陷阱）。
- **B10-d**（`cd712e0`）：**轴 4 `EXPORT_RE` 假阴性**（深审 249 条未涵盖的新发现）——`^\s*export` 的 `\s` **含换行** ⇒ 匹配点落前导空行 ⇒ 「声明行自身不算引用」排除失配 ⇒ **每个导出把自身计 1 引用** ⇒ `zero_cap` 应为 4 却**恒为 0**（**轴 4 长期假绿**；298 导出中 56 个声明行偏移）。修为 `^[ \t]*` 后**露出 4 枚真零调用能力导出**：`AuthError`(`auth.uts:51`)、`getRecorder`/`lastTempFile`(`voice.uts:104/108`)、`stopPeriodicSync`(`sync_client.uts:584`＝深审 D08-10)；前三枚为**深审未涵盖的新发现**（249 条计数下轮应 +3）。按 B1 口径加轴 4 棘轮（基线冻结存量 + 只拦新增 + **清算僵尸豁免**）；4 枚刻意不删（客户端 `.uts`，须编译门）。双负向探针（新增导出 → CRITICAL 且行号正确；基线塞假条目 → 僵尸豁免 CRITICAL）均已还原。
｜教训新增 1 条（**未提交改动所在文件禁用 `git checkout` 还原探针**——本次曾把未提交的 baseline `exports` 段误回滚，已重新补回并提交）｜**待办不变**：B9（须 Qdrant 可验证）、B5（须编译门）、B11 残余 6 项（多需 §5.10 决策）、64 条功能缺陷归属

- 续（同轮）：**B10-e**（`a21e999`）filesize/dup 基线**僵尸豁免清算**——"已不再超阈/已归零"的基线条目报 CRITICAL（口径同轴 4），先逐条对账确认不引入误红（6 filesize + 21 dup per_file 全 OK、total 44=44），双负向探针（阈值抬高→6 条僵尸 CRITICAL；塞不存在文件→1 条）均 EXIT=1、基线按原文精确还原。
- 续：**B10-f**（`58bd68c`）轴 4 **覆盖面补全**（D14-16）——`glob→rglob`（`client/utils/agg/**` 子目录此前**整体不在扫描面**）+ `EXPORT_RE` 补 `default/type/interface/enum`；先量化（+29 导出、其中零调用 1＝`WALK_SPEED_MS`＝深审 D04-12；补 7 类 +5 导出、零调用 0）⇒ 修后导出 **298 → 332**、存量 5；子目录负向探针真红且行号正确。附教训：长正则拆相邻字面量避 E501。
- 续：**B10-g**（`6aaf6a4`）契约快照**再生脚本 + 断言**（D14-7）——新增 `scripts/gen_openapi.py`（写入/`--check`）并接入 `review_agent` 的 `openapi_snapshot`（0 放行/1 阻断/2 环境降级）；**实证现有快照与后端逐字节一致**（239518 字符，此前无任何机器能证）；负向探针（塞幽灵路径）→ 精确定位「快照有而后端无（1）」、门禁阻断，再生后与 HEAD 逐字节一致。附教训：快照单一再生入口，人工手改＝字段级漂移无人能证。
- 续：同轮另修 **B10-d**（`cd712e0`）轴 4 `EXPORT_RE` **假阴性**（`\s` 含换行 → 声明行排除失配 → `zero_cap` 应为 4 却恒为 0）＋ 轴 4 棘轮；**B10-c**（`b980ac0`）错误码**反向棘轮**；**D13-3**（`8555351`）模板补齐 + `env_template` 门禁；**B10-b**（`5690f99`）错误码门禁跨模块盲区 + D11-1 闭环 + 轴 2 反向对拍。**门禁自身可靠性成为本轮主线**（6 个"看着绿实则没覆盖"的假门禁被逐一坐实并修复）。
- 续（第四轮）：**B10-h**（`84f4d20`）**静默转绿 + 覆盖率双阈值**——缺 ruff（`code==127`）/缺 pytest 此前**静默返回 True + [skip]**（报告全绿而 lint/测试从未执行）→ 改为**默认阻断**，仅 `--allow-missing-tools` 可见放宽；覆盖率阈值收敛为单一 `COV_THRESHOLD = 60`（此前本工具 50 vs CI 60 ⇒ 本地绿≠CI 绿）。内存级探针（monkeypatch `run`）验证 argv=60、缺工具默认 `ok=False`。**待环境验证**：50→60 的实际覆盖率须 Docker 可用后跑 `--full`。
- 续：**B10-j**（`f8c407e`）轴 2 **注释判定精确化**（D14-14/15）——行级近似「本行有无 `//`」⇒ **既误报**（块注释/多行 HTML 注释内页面引用被判死路由、注释内 `.ts` 提及报 CRITICAL）**又漏报**（字符串 `http://x` 之后被判为注释 ⇒ 真死路由漏报）；改字符级 `_comment_ranges()`（跳字符串字面量）+ `_in_comment(offset)`。纯函数对照六例 + 文件级负向探针双证。
- 续：**B10-k**（`0b1ec57`）**退出码口径统一**（D14-18）——`review_agent` 落地 **0 通过 / 1 违规 / 2 环境错误**（`ENV_ERR_PREFIX` 打标 + 纯函数 `_classify_failure()` 违规优先 + 报告 `env_blocked_checks`）；此前该工具只有 0/1 ⇒ 环境问题被误报为"代码违规"。5 例纯函数探针全对。残余：`test_agent` 仍只产 0/1（仅加 docstring 交叉引用）。
- 续（第五轮）：**B10-l**（`c9b10d7`）**密钥模式集唯一来源**（D14-9）——`review_agent` 与 `audit_security` 此前**各维护一套且互有缺口**（审计认得腾讯云 `AKID…`/宽版 `sk-`/宽版私钥，提交门禁看不到）⇒ 同一份密钥可能被放行。新建 `scripts/secret_patterns.py`（并集 16 条）共用 + 新增**显式行内豁免** `pragma: allowlist secret`（刻意不用"整目录跳过 tests/"，避免放过真密钥）。探针证明：两处同源、**并集缺失 = []**、四类形态全覆盖；放宽后当场暴露 `backend/tests` 4 处合成值误报 → 改多行写法并逐行标注 → 静态全绿、`test_guard_managed` 9 passed。
- 续：**B10-m**（`c9b10d7`）**`audit_security` 崩溃 + 白名单失效**（既有缺陷）——① `db/models` 早已拆包而代码仍直读 `models.py` ⇒ `FileNotFoundError` ⇒ **该安全审计根本无法跑完**（用 `git show HEAD:` 原始版本复跑同样崩）；② `_ALLOW_PATHS` 用仓库根相对前缀 ⇒ `backend/tests/…` 不匹配、"排除测试"意图**从未生效**；③ 统一合成值抑制口径。修复后**首次真正跑通**，`blocking` 由"跑不完"变为 **1**。
- ⚠️ **重大运维发现（交运维/用户，非本波可修）**：`audit_security` 跑通后报 **最近备份距今 493.0h（≈20.5 天）**，**违反 RPO≤24h**；`key_management/transport/storage` 全 OK。此前该检查因崩溃**从未被评估**（D13-4 记的"RPO 检查恒通过"实为"压根没跑"）——建议尽快跑一次 `scripts/backup_pg.ps1` 并恢复每日备份。
- 续（第六轮）：**B10-n**（`96c39f6`）**UTF-8 兜底同语义 20 处 → 单一实现**（D14-11）——同一段"把 stdout/stderr 切 UTF-8"的代码在 `scripts/*.py` 抄了 **20 处 / 16 文件**，且形态四分五裂（成对 hasattr 守卫 / 仅 stdout / 函数内 / `__import__` 变体 / `for _stream`+suppress / 无守卫裸调用）⇒ 想加一层兜底须改 20 处且必漏。新增 `scripts/gate_io.py::force_utf8()`（安全超集）并全量迁移。证据：`scripts/` 全目录 ruff 通过、17 改动脚本 py_compile 通过、**残留 reconfigure 仅剩 gate_io 自身**；门禁工具实跑全绿。
- 续（第七轮）：**B10-o**（`e7e449b`）**退出码口径单一来源 + 修 `test_agent` 姊妹假绿**——① 口径与判定抽到 `scripts/gate_exit.py`（`ENV_ERR_PREFIX`+`classify_failure`），`review_agent`/`test_agent` 共用；② **又一个"报告全绿但测试从未跑"**：`test_agent` 在 pytest/pytest-cov 缺失时 `return True + [skip] 缺依赖` ⇒ 改为**环境错误（退出码 2）**默认阻断；③ `test_agent` 加 `env_blocked_sections` + 0/1/2 三态；④ `audit_harness` 排除集 `CLIENT_EXCLUDE_DIRS` 合并硬编码 2 处（D14-13 半）。证据：探针 4 例全对（含违规优先）+ 源码断言无旧写法；`scripts/` 全目录 ruff 通过；三工具实跑正常。

## ⛔ 第七轮结束状态 · 剩余范围全部受阻（需用户动作或外部状态变化）

- **B9 端口/边界收口**：验证测试依赖 **Qdrant**；**Docker Desktop 自本轮起连续多轮均未运行**（每轮 `docker ps` 均报引擎管道不存在，且 `Start-Process` 等待 90s×2 仍未就绪）⇒ **无法验证、不做**（遵循"未跑验证不许声称完成"）。
- **B5 客户端拆分 / 客户端侧漂移（D04-3 等）**：需 HBuilderX **编译门**，本机不可用。
- **B11 残余 6 项**（D02-7/9、D05-9、D07-14、D09-10、D04-3、D12-7）：多需 **`docs/决策台账.md §5.10` 的权威决策**（尤以 `schema.sql` vs ORM），或落在客户端 `.uts`（同样受编译门限制）。
- **64 条功能与安全缺陷**（含 P0 10 条）：待用户拍板**归属波次**（另开功能波 / 并入 4b）。
- **门禁域残余（低价值）**：`D14-12` subprocess 双实现（签名差异 + OOM 分支）、两工具**跨文件**目录排除清单、`D14-22` 报告 schema、`D14-23` CI schema-drift job 仅 schedule —— 均为外观/一致性级，已登记待后续顺手做。
- **待环境验证（如实标注）**：`COV_THRESHOLD` 50→60 后实际覆盖率是否 ≥60，须 Docker 可用后跑 `--full`。
- **待用户处置的运维事项**：**最近备份距今 ≈20.5 天（违反 RPO≤24h）**——由 `audit_security` 首次跑通后暴露。

## ✅ 第八轮 · Docker 启动后：解除阻塞 + 完成 B9（端口/边界收口）

- **环境解锁**：Docker Desktop 由 `starting` 变为就绪（重启一次后）→ `yishu-redis` / `yishu-qdrant` Up；**Qdrant HTTP 200**（`yishu_contents`/`corrections`/`yishu_test_rag` 等集合齐备）⇒ 全量测试与 B9 验证面恢复可用。
- **B10-p 修导入回归**（Docker 起后全量门禁当场抓到）：B10-n 把样板抽成同目录 `gate_io` 后，**5 个会被后端按包导入**（`from scripts.x import …`）的脚本在该路径下 `sys.path` 无 `scripts/` ⇒ `ModuleNotFoundError` ⇒ **pytest 收集中断 + research 段崩**。修：双路径导入。证据：五处按包导入冒烟全成功、受影响测试 **21 passed**、research ✅。**教训已登记**：`py_compile`/`ruff` 查不出导入期缺模块。
- **B9a**（`44a837c`）事件域门面收口：`l3_lifecycle` 由 `events/timeline.py` 再导出 ⇒ **API 层不再直连算法包**（D04-16）。证据：`test_event_sync + test_agg_reference` **23 passed**；API→`event_aggregation` 直连 = 0。
- **B9b**（`32b4a89`）rag 的 LLM 调用全走 `llm_ops` 门面：`rewrite_query` 改导入 + 新增 `llm_ops.image_caption` 转发（`prompt=None` 沿默认提示词免漂移；属性访问转发保住测试打桩面）⇒ rag→`external.dashscope` 直连归零（D05-13）。证据：5 文件 **79 passed**。
- **B9c**（`8286327`）存储后端**注册表** + COS **唯一构造点**（D02-3/D02-13）：`BackendSpec` 注册项 ⇒ **新增后端只改 1 行**（原 7 处）；三单例全局收敛为一个 `_INSTANCES`；`build_cos_raw_client()` 唯一构造点；`cos_sts_configured()` 归位存储层 ⇒ **API 不再直读 COS 私有字段**。证据：**探针 8 项断言全过**（含 fake 容量守卫仍生效、源码断言唯一构造点）；4 文件 **83 passed**。
- **D05-16 改判**：`correction._get_store()` 早已用共享 `get_qdrant_client()`（P2-04）⇒「自建第二套 Qdrant」已过时；残余"裸调用未走门面"是无收益间接层且会**变更 collection schema**（行为变更）⇒ 登记不改。
- **验收（第八轮末）**：**全量 pytest 856 passed / 4 skipped / 20 deselected（EXIT=0）**；**`review_agent --full` ✅ 全绿（EXIT=0）**，含 `tests`（pytest + api_smoke + research）与 `openapi_snapshot`；**覆盖率 84.10% ≥ 60%**（阈值 50→60 收紧已实证）。工作树干净；门禁钩子全程生效、未用 `--no-verify`。
- **B9 收口后仍待办**：B5（需 HBuilderX 编译门）；B11 残余 6 项（多需 `决策台账 §5.10` 拍板）；**64 条功能与安全缺陷**待拍板归属波次；门禁域低价值残余（D14-12/22/23）；**运维：备份超期 ≈20.5 天（RPO≤24h）**。

## ✅ 第九轮 · 编译门恢复（用户手动起 HBuilderX）：B5a/B5b/B5c 客户端拆分 + B10-q 门禁修正

- **前置（用户拍板"备份过期了就删，其余按推荐"）**：重跑 `scripts/backup_pg.ps1` 出**新 dump 并 pg_restore 验证（388 个 TOC 条目）**，删除过期备份 ⇒ `audit_security` 的 `backup` 项**阻断数归零**（此前 493h 超期项已消）。§5.10 待拍板 3 项按推荐落定（登记 `docs/决策台账.md` §5.10）。**编译门**：用户**手动启动 HBuilderX** GUIs ⇒ `cli launch app-android --compile true` 可用（B5 由"顺延"解除）；HBuilderX 5.24 迁移已在 09-01 落地，develop 基线冷编译干净。
- **B5a（`000101f`）`play.uts` 按域拆分**（L-04）：653 行 6 域 → `play_{echo,interview,messages,favorite,trash,content}.uts`（70/125/182/53/63/181），10 调用点改写。证据：逐字节等价（6 模块体 == `HEAD:play.uts` 切片；导出 28=28；2 私有 helper 未外泄）+ 残留 grep 空 + **冷编译成功（0 error）**。⚠️ **平台约束坐实**：`client/utils/*.uts` **不支持** `export {…} from './x.uts'` 再导出（Rollup 视目标为 JS ⇒ `[plugin:uts] Expression expected`）⇒ "门面兼容再导出"不可行，一律改调用点直连域模块。
- **B5b（`40fd672`）`sync_client.uts` 按职责拆分**（L-05）：705 行 → `sync_{types,queue,local,pipeline,schedule}.uts`（77/84/86/291/101），6 调用点改写（`App.uvue` 保相对路径）。证据：5 模块体按原位置拼接 == `HEAD:sync_client.uts` 63–705（非空白行零丢弃；导出 22=22）+ **冷编译成功（0 error）**；表面增量如实登记（6 常量 + 4 函数由私有改 `export`）。
- **B10-q（随 `40fd672`）轴 4 注释计数假阴性**：B5b 生成的模块 doc 头含「对外导出：…」**当场暴露** `audit_exports` 用裸 `\bname\b` 全文本计数、**注释里提到导出名也算引用**（B10-d 只修了 `\s` 含换行那层，此为其残层）⇒ 真死码被注释掩盖。修：复用轴 2 的 `_comment_ranges/_in_comment` 剔除注释 + 预读缓存。**量化**：零调用能力导出 **4 → 9**，新露出 4 枚真死码（`AGG_CHECK_ON_DEVICE`/`invalidateTimelineCache`/`isIgnoredEvent`/`parseErrorString`，逐枚 grep 证实代码零引用）按棘轮冻结进 baseline。**反向探针**（导出仅在自己 doc 注释被提及）→ **A 漏判（`zero_cap=4`）／B 捕获（`zero_cap=10`）**，门禁 `[CRITICAL] 新增` @ `:6`、EXIT=1，已删探针；常规态 `audit_harness all` **无 CRITICAL**。
- **B5c（本轮）`uploader.uts` 按分节拆分**（L-06）：628 行 → `uploader_{types,pending,net,queue,photo,batch}.uts`（58/55/59/120/93/185），8 调用点改写。证据：区间**连续覆盖 59–628**、拼接**逐行一致**（非空行 516 vs 516）；**导出面改由脚本自动推导**（13 个原私有符号自动提升 export、原 14 个 export 全保留、共 27；结构上规避 B5b 那类"漏算私有符号"坑）；**冷编译成功（51s，0 error）**。⑤ 唯一语义细节已分析登记：末尾 `onNetworkRestored` 钩子随 `maybeUploadHeldOnWifi` 落入 `uploader_batch`，**启动链 `pages/shell/shell → <TabIndex> → uploadBatch`** 仍开屏即注册 ⇒ **行为等价**。
- **同步的文档漂移清理**：`client/README.md` 的 utils 清单（26→41 个 .uts；`uploader.uts`→6 模块；`play.uts`→6 模块；`sync_client.uts`→5 模块）已随拆分对齐，避免制造新声明漂移。
- **B5d（本轮 · 金丝雀）`detail.uvue` 样式外置**（L-08）：`<style>` 591 行**纯移动**到新文件 `client/styles/detail.css`，uvue 侧只留 3 行 `@import '@/styles/detail.css';` ⇒ **1167 → 577 行（<800，轴 5 销项）**。**先做能力前置探针**（吸取 UTS 再导出不可行的教训）：实测 ① ucss **支持** `<style>` 内 `@import` 外部 `.css`——**无需 scss 插件**（本机无 scss 插件、本仓无先例）；② `.uts` 组合式函数（`import { ref } from 'vue'`）**可**被 `<script setup lang="uts">` 引入。证据：css 内容**逐行一致**（591 vs 591）+ **冷编译成功** + **产物取证**（`GenPagesDetailDetailSharedData.style.bytes` 含真实类名 `page-root`/`detail-scroll` ⇒ `@import` 被真正处理，而非静默丢弃）+ baseline 条目已删且 `audit_harness all` **无 CRITICAL**。教训已登记（"编译通过 ≠ 样式生效，须查产物 bytes 类名"）。
- **B5.2e（本轮 · 样式半）`RecordSheet`/`TabIndex` 样式外置**（L-01/L-02 的样式半）：沿用 B5d 已证机制（整块 `<style>` 纯移动 + uvue 侧 `@import`）——`RecordSheet` style 858 → `client/styles/record-sheet.css`（**2209 → 1354 行**）；`TabIndex` style 680 → `client/styles/tab-index.css`（**1742 → 1065 行**）。两者仍 >800（script 1097/851 未动）⇒ **保留 baseline 条目并下调计数**（2208→1354 / 1740→1065）。证据：两 css **逐行一致**（846 vs 846 / 655 vs 655）+ **冷编译成功** + **产物取证**（`RecordSheet.style.bytes` 含 `scrim`/`grab`、`TabIndex.style.bytes` 含 `header-title`）+ `audit_harness all` **无 CRITICAL**。
- **B10-i（本轮 · 第六轮）门禁自身可靠性 4 项收口**：① **D14-23** CI `schema-drift-weekly` 原为 `continue-on-error: true` ⇒ **该 job 永绿、漂移无任何信号**（与同文件 `pip-audit-weekly`「发现即失败」自相矛盾）→ 去掉 `continue-on-error`（仍仅 schedule/dispatch 触发、不进 push/PR，但**定时漂移即红=告警**）；② **D14-22** 新增 `scripts/gate_report.py`（`SCHEMA_VERSION`+`COMMON_KEYS`+**带兜底** `write_report`），三工具机读报告统一信封、自有键全保留；③ **D14-12** 新增 `scripts/gate_proc.py` 单一 subprocess 实现（原 `review_agent`/`test_agent` 各写一份且超时/env/OOM 分支各异）；④ **D14-6** 轴 1 字段级漂移 → **判定已被 B10-g 字节级 `openapi_snapshot` 覆盖**（用审计自己的判据做反向探针：给 `SyncPushResult` 加字段 → 轴 1 仍绿、`openapi_snapshot` FAIL 且报"差异在字段级"），**不需要新增代码**。证据：`yaml` 解析通过 + 报告公共键校验 + 不可写路径兜底探针（`[WARN]`/`EXIT=0`）+ 127/124 行为探针 + 源码断言 + 两工具实跑 ✅；`ruff scripts/` 全绿。
- **B11（本轮 · 第七轮）声明漂移残余收口**：**D05-9 ✅** rerank 模型名三方不一致 → 权威值 `bge-reranker-v2-m3`（config 默认 + 两套 env 模板 + pull_models + B2 设计文档），改 **5 处**陈旧值（含 `rerank.py:57` 删 fallback 字面量 ⇒ 单点化；行为等价：置空时两分支都 `return None`）；**D02-7 ✅** `photos/` 键布局两套 → 新增 `services/media_keys.py::photo_object_key` **单点化**（`protocol._final_key` 委托 + `photo_content` multipart 路径改走同布局；`derive_thumbnail_key` 为 prefix 级不受影响）；**D04-3 ✅** `AGG_CONFIG["night"]`/`["gps_speed"]` 写了无人读 → `night` **接线**到 `st_dbscan`（值相同 ⇒ 行为等价）+ 删冗余 `gps_speed`（消费方直用常量）；**D12-7 ✅** `uvue_gen/audit_report.md` 死证据（引用不存在的对拍器）→ 文首加**失效声明**；**D02-9 ⏸ 登记未改**（扩展名三表不一致，收敛必改 MIME/受理格式 = **行为变更** ⇒ 移交功能波；已在三处加交叉说明）。证据：`test_rag` 31 passed + 5 文件 80 passed + 聚合 3 文件 31 passed + **内存级非空转探针**（改 night 配置 → 两时间戳翻转 ⇒ 确已接线）+ ruff 全绿。**⚠️ 接线暴露新发现（登记）**：`agg_types ↔ st_dbscan` **模块级循环依赖**（既有结构问题，本批以函数内局部 import 规避）。
- **B5.2f-1（本轮 · 第八轮）波形缓存 5 份同构副本 → `useWaveform` 组合式函数**：同一段 ~17 行"`contentId → /waveform` 峰值缓存"实现**被复制 5 份**（`TabIndex`/`TabSearch`/`detail`/`favorites`/`theme-detail`）⇒ 新增 `client/composables/useWaveform.uts::WaveformCache`（唯一实现），5 组件改 `const wf = new WaveformCache()` + `wf.waveformOf/loadWaveform`。证据：**等价性证明脚本**（5 份块归一化后均为同一组 **17 条逻辑行**、composable 覆盖全部、缺失 `[]`）+ **冷编译成功**（**首轮失败被当场抓到**：我的 import 重写脚本把 `", ".join` 误写成 `" ".join` ⇒ detail 多符号 import 丢逗号 ⇒ `Unexpected token, expected ","`，已修并复编译通过）+ 行数合计 **−91**（新增 composable 40 行）+ 轴 5 baseline 按"棘轮只许收缩"**下调**（TabIndex 1065→1046 / favorites 974→957）。**⇒ B5.2f 第 1 步完成；L-01/L-02 仍 >800 未销项，"真机渲染复验"待设备。**
- **B5.2f-2a（本轮 · 第九轮）`RecordSheet` 圆点+轮盘动画 → `useRecordAnimations`**：圆点动画（176 行）+ 轮盘公转（42 行）纯移到新增 `client/composables/useRecordAnimations.uts`（`DotSpec`/`DotPt` + 模块级只读常量/预计算轨道表 + `RecordAnimations` 类；原模块级可变状态 → 实例字段；原三处模块级初始化 `buildDotTrack/buildDotPts/dotRender(0)` → **构造器**；原函数仅改名；`dotCls` 原读组件 `recording.value` → 改**入参**）。组件侧删 2 块 → `const ra = new RecordAnimations()` + **顶层绑定** `const dotPts = ra.pts`（模板自动解包）+ `dotCls` 薄包装 ⇒ **模板零改动**；轮盘 4 处调用点改写为 `ra.start/stop/pause/resume`。证据：**冷编译成功** + 残留旧调用名 **= 0** + `RecordSheet` 1354 → **1135（−219）** + baseline 下调 1354→1135。
- 🚨 **GAP-1（本轮 · 第十轮）新发现并补门禁：HBuilderX 客户端「编译成功」只覆盖语法、不覆盖符号解析**——B5.2f 实测：`RecordSheet.uvue` 里 `new RecordAnimations()` 等 **8 处符号完全没有 import**（`useRecordAnimations` 2 + `custom_labels` 6），冷编译**连续两次报「项目 client 编译成功」**（对照：import 丢逗号这类**语法**错误会被 `Unexpected token, expected ","` 抓到）⇒ **把「编译通过」当跨模块引用成立的证据是不成立的**。补位三重：① 新增 `scripts/audit_client_imports.py`（扫描 `client/composables|utils` 导出符号的"用了却没 import"；剔注释+字符串字面量误报 26→10→8；`.uvue` **只对 `<script>` 区段**做 JS 剔除，避免模板引号配对吞行造成**漏报**）；② `audit_harness` 新轴 **`client_imports`**；③ 接入 `review_agent.check_audit_axes`（**快/全量门禁均跑**）。**端到端反向探针**：删掉 1 行 import → `review_agent` 直接 **❌ 阻断** 并点名 `RecordAnimations`/`DotPt` → 字节级还原 → 复跑 ✅。教训已登记（含"反向探针会写失败状态文件、随后须再登记一条教训"的流程性知识与"禁止删状态文件绕过门禁"）。
- **B5.2f-2b（本轮 · 第十轮）`RecordSheet` 自定义标签助手 → `client/utils/custom_labels.uts`**：`readStoredCustomLabels`/`persistCustomLabels`/`customOn`+4 个 chip 类名助手（原 `isCustOn` 读组件 `manualLabel.value` → 改**入参** `manual`）；组件只留 3 个 ref + 3 个改状态函数；**刻意不与内建标签对齐选中语义**（内建=手选优先→AI 预选；自定义=只看 `manual=='custom:'+名称`，因 AI 从不预选自定义）⇒ 逐字等价。证据：`RecordSheet` 1135 → **1084（−51）**；4 个模板调用点改带参；冷编译成功；轴 6 扫描 0 违规；baseline 下调 1135→1084；顺带统一 6 个文件新增 import 行的缩进为 Tab。
- **B5.2f-2c（本轮 · 第十一轮）`RecordSheet` 模板取值封装 → `client/utils/record_ui.uts`**：4 个**无状态纯函数**（`fmtRecTime`/`recSecFromMs`/`cellCls`/`imgCls`，原设计注释与峰宝拍板记录**逐字保留**）纯移动；`setInfoTime`（写组件 ref）留在组件内；模板按名调用不受影响。证据：`RecordSheet` **1089 → 1054（−35）**（顺带**消除**上一轮我新增 import 造成的 +5 增长 WARN）；**冷编译成功**；轴 6 扫描 0 违规；baseline 按棘轮**下调** 1084→1054。
- 🧭 **B5.2f 剩余部分需「设计决策 + 真机」同批（本轮如实提出，未硬做）**：`RecordSheet` 1054 / `TabIndex` 1046 距 800 尚差 **−254 / −247**，但**剩余 script 全是表单编排逻辑**（照片/文字/语音三段、L2/L3 归并），其依赖组件状态（`photos`/`recording`/`transcript`/`days` 等 10+ 个 ref）与 `emit`/动画实例 ⇒ 继续抽**必须重新分配状态归属**（把整块 view-model 移入 composable 或拆子组件），这**不再是「纯移动」**，且运行期行为（录音/上传/归并/动画）**只有真机可验** ⇒ 按"探索性设计先探讨"的规则，提请用户决策后再执行。
- **B5.2f-2d（本轮 · 第十二轮 · 方案 A 子步 1）`RecordSheet` 语音录制状态机整块进 composable**：用户拍板**方案 A（整块 view-model 进 composable）**后执行——13 个语音状态 ref（`recording`/`recordSeconds`/`recordTimer`/`recState`/`lastTapAt`/`recordHint`/`voiceHints`/`transcribing`/`transcript`/`emotion`/`guardMsg`/`lastVoiceDuration`/`lastVoiceFile`）+ 6 个状态机方法（`setRecordingOff`/`toggleRecord`/`pauseRecordNow`/`endFromTap`/`resumeRecordNow`/`stopRecordNow`，163 行）→ 新增 `client/composables/useVoiceRecord.uts::VoiceRecorder`；注入 `anim`（动画实例）、`onStopped`（组件 `onRecordStopped`，暂留）、`resetAiLabel`（清 aiLabel 动作，等价替换原 `aiLabel.value=''`）；组件退化为**薄绑定层**（12 个顶层 ref 绑定 + 6 个薄包装，模板仍自动解包）。证据：`RecordSheet` **1054 → 889（−165）**；**冷编译成功**；轴 6 扫描 0 违规；baseline 下调 1054→889。
- 🛠 **本轮同时暴露并修掉 4 个"我自己制造的"缺陷（全过程留证）**：① **轴 6 真抓到回归**——我把组件 voice import 瘦身时误删 `recorderState`/`stopRecord`，而 `closeForm()` 仍在用（force-release 路径）⇒ 轴 6 立即点名两处；② 生成的 composable 类内方法误留 `function` 关键字；③ 内部方法互调未加 `this.`（会变未定义调用）；④ 组件改写时**先删声明再用旧索引切割**导致错位（编译报 `Unexpected token (885:0)`）。④ 之前那句"可疑未注入标识符体检"脚本**主动抓出了 `aiLabel` 漏注入**。⇒ 「生成式改写必须配静态体检 + 真实编译」，且**轴 6 已有实测战功**。
- 🎯 **B5.2f-2e（本轮 · 第十三轮 · 方案 A 子步 2）语音收尾三函数迁入 → `RecordSheet` 首次落到 800 以下 ⇒ L-01 销项**：`onRecordStopped`（转写/长录音持久上传）/`submitVoice`/`afterVoiceSaved`（147 行）作为类方法迁入 `useVoiceRecord`；`saving` 状态一并迁入；**撤销** 2d 的 `onStopped` 注入（`onRecordStopped` 已在类内），新增注入 `emitSaved`/`emitClose`/`setVoiceStage`/`effLabel`/`remarkTrimmed`/`resetFormFields`（把 `emit('saved')`、`voiceStage.value=…`、`manualLabel!=''?…:aiLabel`、`remark.value.trim()`、收尾三行清态逐一改为注入回调，**行为等价**）。证据：`RecordSheet` **889 → 753（<800）**；**冷编译成功**；轴 5 **无 CRITICAL**；**axis-5 baseline 条目按 gate 要求删除 ⇒ L-01 销项**（gate 原话"已不再超阈……请从基线删除该条"）；轴 6 0 违规。
- 🔎 **GAP-1 强化数据点（本轮）**：我的整文件正则把**方法声明**也写成 `this.afterVoiceSaved(contentId: string, …): void {`（**非法类成员语法**），而 **`项目 client 编译成功` 仍报绿**！⇒ 客户端编译门**连类成员非法语法都放过**（只有解析级 `Unexpected token` 才会红）。同一轮里 `saving` 重复声明**倒是被编译抓到**（属绑定级）。⇒ **强化结论：客户端"编译 0 error"不能作为结构正确性证据**，必须配 轴 6 + 静态结构检查 + 真机。
- **⚠️ 未闭环（如实标注）**：① **真机项未跑**（`adb devices` **无设备**）：B5c 上传、B5d/B5.2e/B5.2f-1·2a·2b·2c·2d·2e 的渲染/波形/圆点轨迹/轮盘公转/自定义标签交互/**录音状态机与保存收尾全链路**、**L-01/L-02 真机验收** 均待设备；② **L-02（`TabIndex` 1046，差 −247）未完**：按方案 A 迁 L2/L3 归并 + 照片挂载两块；③ **L-12 令牌收敛**（`design_tokens.json` 现 0 引用）**另立令牌波**；④ 64 条功能与安全缺陷 → 已拍板**另开「功能修复波」**（台账 §5.10 拍板 10.1）。

- **B11 收尾（⑦⑧）**：**D09-10 ✅** wechat_messages.status 三方枚举/默认值不一致 → ORM 定义 `WECHAT_MESSAGE_STATUSES`（唯一来源）+ schema.sql 注释对齐（**未改 DDL 默认值**，属漂移迁移待窗口）+ **新增防漂移门禁测试**（反向探针证明非空转，还暴露首版正则漏数字的盲点并已修）；**D07-14 ⏸ 登记未改** 三套 dimensions 读路径——实读澄清**云侧并无重复**（`display_dimensions` 已单点化；`export._profile_out` 属原始导出、非展示口径），真正缺口是**跨语言平行实现**（客户端用英文 dim id 作标签）⇒ 目标"不再泄漏英文 dim id"= **UI 文案变更**，移交功能波（两处 docstring 已交叉说明）。**⇒ B11 结构类项全部处置完毕**（4 修 + 1 加门禁 + 2 登记）。

## ✅ 第十轮 · L-02 销项（`TabIndex` 抽出）+ GAP-2（类成员假绿面 → 轴 7 + 修 P0 回归）（2026-09-25）

- 🚨 **复核 f333430 时发现 P0 回归并修复 —— GAP-2 成立**：B5.2f-2e 把 `saving` 迁入 `useVoiceRecord.uts` 时，**方法体已写 `this.saving.value` 却漏声明 `saving` 字段** ⇒ 真机 `submitVoice` 必 `undefined.value` 崩溃。**两道门同时失守**：① HBuilderX 编译报绿（GAP-1 已证：编译只覆盖语法/解析）；② **轴 6 也抓不到**——它只查「用了模块导出却没 import」，`this.<名>` 是**类成员访问**、不是跨模块符号。修复＝补 `saving = ref(false)`（恢复迁移前的并发保存守门）。⇒ **跨模块符号（轴 6）与类成员（新轴 7）是两道独立假绿面**。
- 🛡 **新增轴 7 `scripts/audit_class_members.py`（本波第二道客户端静态补位）**：扫描 `client/**/*.uts|*.uvue` 所有类，声明集＝类体**深度 0** 的字段/方法；覆盖两个面——① `this.<名>` 不在本类；② `const x = new Cls(…)` 之后 `x.<名>` 不在 `Cls`（实例指涉：L-02 抽 composable 后组件大量经实例调用，属同一假绿面）。**挡误报**：`extends` 类整体跳过（继承成员静态不可知）、同名变量非「**全部**赋值皆 `new Cls(`」则跳过（实测挡下 `uploader_batch.uts` 的 `held`——它既是 `new UploadProgress(…)` 又是 `heldPhotos()` 数组）。接入 `audit_harness` 新轴 `class_members`（含 `all`）+ `review_agent.check_audit_axes`（快/全量均跑）。证据：全仓 **76 类 0 误报**（3 个 extends 跳过）；**反向探针两例**（删 `saving` → 报 `this.saving`；`pa.attachAll`→`pa.attachAllZZZ` → 报 `pa.attachAllZZZ`）**均 EXIT=1 且字节级还原**；教训已登记 `docs/lessons.md`。提交 `dac0625`（缺陷 + 轴 7，`review_agent` 快速门禁 ✅）。
- 🧭 **L-02a（方案 A 子步 3）`TabIndex` 照片路径 / 挂载 / 照片详情 → `usePhotoAttach`**：`PhotoPathEntry` + 照片态（`localPhotoPath`/`eventPhotoIds`/照片详情四态）+ 两张**非响应式索引表**（`photoUrlById` 服务端票据 URL、`localPhotoPathMap` O(1) 本地查表）+ 7 方法（`photoPathOf`/`lookupEventPhotos`/`attachEventPhotos`/`onPhotoTap`/`closePhotoDetail`/`jumpFromPhoto`，注释与「2026-08-31 重写」实锤记录**逐字保留**）纯移动；`attachPhotos()` 更名 **`attachAll(days, pending)`**——原读组件 `days.value`/`pendingEvents.value`，改**入参**（渲染管线核心留组件、时序零改动）；新增 `addLocalPath`/`addEventPhoto` 把 `handleBatch` 里「数组 push + O(1) 查表 set」两处同语义写入收纳为一个方法（同进同出，防查表漂移）。证据：`TabIndex` **1046 → 899（−147）**；**冷编译 `项目 client 编译成功`**（48.7s）；轴 6/7 **0 违规**。
- 🎯 **L-02b（方案 A 子步 4）`TabIndex` 卡片操作 / 拆分 → `useEventOps` ⇒ L-02 销项**：拆分四态 + 13 方法（`onCardOps`/`doConfirm`/`confirmPending`/`ignorePending`/`patchEventById`/`removeEventById`/`getPrevL1Id`/`doMerge`/`doSplit`/`toggleSplitItem`/`confirmSplit`/`cancelSplit`/`splitTimeText`）纯移动；注入四个**取值函数**（不能传快照）：`getCurrent`（组件 `currentEvents` 是 `let`、会被整组浅替换）+ `render`（原 `renderFromEvents`）+ `refresh`（原 `refreshSilently`）+ `getDays`（原 `days.value`）；组件只留 3 个模板入口薄包装。证据：`TabIndex` **899 → 738**（累计 **1046 → 738，−308**）；**冷编译成功**（36.8s）；轴 5 **无 CRITICAL**；**axis-5 baseline 条目按 gate 要求删除 ⇒ L-02 销项**（存量超阈 **4 → 3**）；`audit_harness all` **无 CRITICAL**（INFO 18）。
- 👁 **L-02b 顺带发现（登记交功能波，非本波修）**：模板内**已无**拆分面板与照片详情浮层 ⇒ `showSplitPanel`/`splitItems`/`splitLoading`/`confirmSplit`/`cancelSplit`/`toggleSplitItem`/`splitTimeText` 与 `showPhotoDetail`/`photoDetail*`/`closePhotoDetail`/`jumpFromPhoto` 均属**模板不可达 UI 状态**（用户仍可经卡片「⋯」触发 `doSplit`，但无节点渲染该面板）= **功能缺口**。本波只纯移动，按原样搬迁 + 留此登记（避免"搬迁即修"越界）。
- 🎯 **L-18/L-19/L-20 样式外置 ⇒ 轴 5 filesize 棘轮清零（第十六轮）**：`TabAi.uvue` 974→**469**（style 507 行 → `client/styles/tab-ai.css`）/ `favorites.uvue` 957→**500**（style 459 → `favorites.css`）/ `manage.uvue` 891→**466**（style 427 → `portrait-manage.css`）——沿用 **B5d/B5.2e 已证机制**（整块 `<style>` **纯移动** + uvue 侧只留 `@import`），**零 script/运行时改动**（比抽 composable 风险更低，故优先选它）。证据：① **等价性**＝「当前 uvue + 还原 css」与 `git show HEAD:<file>` **按行尾归一后字节全等**（TabAi 工作区 CRLF、git blob LF，差值恰＝行数；**教训：字节比对前必须归一化行尾，否则会得出假"不等"**）；② **冷编译成功**（ready in 67.8s）；③ **产物取证**＝`GenComponentsTabAiTabAiSharedData.style.bytes` 含 `ai-root`/`ai-header`、`GenPagesFavoritesFavoritesSharedData.style.bytes` 含 `page-root`/`nav-title`、`GenPagesPortraitManageSharedData.style.bytes` 含 `page`/`serif` ⇒ `@import` 被真正处理；④ **三条 baseline 条目删除 ⇒ `audit_harness filesize` 报「存量超阈 0 个」**。
- **本波结构类清单已清（终态）**：**L-01**（`RecordSheet` 753）/ **L-02**（`TabIndex` 738）/ **L-18/19/20**（`TabAi` 469 / `favorites` 500 / `manage` 466）**全部销项**，轴 5 存量超阈 **4 → 3 → 0（allowlist 清空）**。**仍待真机（不可用）**：B5c 上传、B5d/B5.2e/B5.2f 全子步的渲染/波形/动画/录音保存全链路、**L-01/L-02/L-18/19/20 运行验收**。**另立波**：L-12 令牌波、64 条功能修复波。
- ✅ **全量门禁实跑（2026-09-25 · Docker/Qdrant 已起）**：`python scripts/review_agent.py --full` → **EXIT 0 / ✅ 审核通过**（`.cowork-temp/test-report.json` `passed=true`、`blocking_sections=[]`、`env_blocked_sections=[]`）：`syntax` **376 文件 ✅** / `lint` ✅ / `secrets` ✅ / `structure` 无 CRITICAL / `audit_axes` 无 CRITICAL / `env_template` ✅ / `openapi_snapshot` ✅（239518 字符逐字节一致）/ `tests` ✅（pytest 主套件 + `-m rag` 分组 `--cov-append`，**"Required test coverage of 60% reached. Total coverage: 84.59%"**）/ `api_smoke` ✅ / `research` ✅ 18 场景。⇒ **承 §8.3 B10-h 的「覆盖率 50→60 待环境验证」就此解除**（此前"无法确认"的如实标注现由实测取代）。
- 🧹 **文档口径对账（同轮，防"多窗口漂移"）**：清掉 4 处**已过期**的待办勾选（`checklist` A7 拍板项 / B5.2f"未做" / `tasks` A7 / B10-b / B10-i / B5 巨文件拆分），并把 `review_agent --full` 的实测读数回填 checklist/tasks/ledger。**说明**：这些是**状态记账漂移**（工作早已完成却仍显示待办），非新工作量；按 AGENTS「改任何全局数字必须多处同步」纪律一次性校正。

## ✅ 第十一轮 · 令牌波开波（方案先行）+ 三裁决登记（2026-09-25）

- 🧭 **用户三裁决已落定并登记**（决策台账新 **§4.16**）：① **TabIndex 悬空面板＝不恢复**（git 取证：08-29 `cd41f18`「像素级UI还原」重写本页时删掉的模板节点，未迁移未新建组件，且 `index_canvas.json` 亦无此两帧＝有意为之；**非本次重构所致**，悬空逻辑无害）② **客户端↔Agent 接线 → 归「功能修复波」** ③ 波次顺序 **先令牌波、再功能修复波**。
- 📄 **令牌波开波（用户拍板"方案文档先行"）**：产出 `.trae/specs/design-token-convergence-wave/spec.md`。
  - **输入分布（本轮实测）**：38 个样式承载文件（32 内联 `<style>` + 6 已外置 css）＝**7400 行**；hex **762 次/56 种** + `rgb()/rgba()` **190 处** + 渐变 **10 处** ⇒ **~962 个颜色位点**；模板动态 `:style=` **19 处**；`var(--` **0 次**；`design_tokens.json` 仅 **52 个叶子值**。
  - **五个结构性差异**（比数字更关键）：① tokens.dimensions 是 **390 画布 px** 而代码是 **750 rpx**（非 1:1）② 令牌集**完全没建模** rgb/渐变/阴影 ③ 只有单层"用途色"、**无语义别名层** ④ 19 处动态绑定需单独一簇 ⑤ `effects.card_shadow` 非合法 CSS。
  - **平台能力**：✅ App ucss **支持 `var()`**，官方示范的声明位是 **`app.uvue` 里的 class**（`:root`/`page` 不可用、本仓 0 处尝试）；⚠️ 本仓实锤 **App 端样式不继承**（`App.uvue:95-113`"勿改回"注释）⇒ **V1 变量作用域 / V2 跨文件可见性未验证＝方案成败点**；⚠️ `theme.json` 只管 pages.json/tabbar。
  - **前沿**：**W3C DTCG Format Module 2025.10**（2025-10-28）已成首个稳定标准（`$value`/`$type`+路径别名），SD v4/Terrazzo/Figma 均读写；但本仓 tokens **非 DTCG 形态**；单端项目**不建议引 SD 本体**（自写 ~100 行转换器更省）。
  - **方案对比 A/B/C + P1–P5 分期**已写入文档；**6 项待拍板**（DTCG 与否 / 探针优先 / 基准 750rpx vs 390px / 分期 / dark mode / P3 目视挂账）。
- ⚠️ **如实标注**：P3 的**目视真机验收**依赖设备（`adb` 无设备）⇒ 门禁/编译/产物取证可做，**目视挂账**；未拍板前**不动任何令牌/样式代码**。

## ✅ 第十二轮 · 功能修复波续执行（7 批 · 2026-09-25 会话）

> 入口：`.trae/specs/functional-fix-wave/spec.md` §4（逐批提交与证据）；本节只记速查结论。

- 🎯 **A 段 17 条 P0 全部处置完毕**（前序簇① D04-1/2/14/15、簇② D08-1/2/3/5 + 本会话 7 批）。
- 🧱 **本会话 7 批（每批独立提交 + 快速门禁 + 受影响测试）**：
  | 批 | 提交 | 缺陷 | 一句话 |
  |---|---|---|---|
  | 1 | `da8b318` | D02-2/D09-2（P0）+D09-14 | 存储键命名空间**单一来源** + 补 `wechat/`（微信原件此前恒 401）+ `.amr` MIME |
  | 2 | `2c1dc05` | D10-1/2（P0）+D10-3/4/5/12 | 护栏 fail-safe 收口（`verdict_action` pass 优先；托管空响应不再放行；4 链走策略入口；硬/软回流分流；ASR 打码） |
  | 3 | `b1f2488` | D05-3（P0） | 检索过滤器键集单一来源 + **未知键 fail-closed**（隔离键静默丢弃＝跨用户召回） |
  | 4 | `adfd4e4` | D07-1（P0） | 画像枚举集随镜像分发 + 启动自检（容器内画像首调 500 根治） |
  | 5 | `5f5c37c` | D09-1（P0）+D09-3/4/7/8/12 | 微信主链贯通（绑定表 ORM+迁移+解析+端点）、删掉走全局软删、应用 Secret 独立、回调 offload、WECOM 别名、缺 MsgId 403 |
  | 6 | `634b4b4` | D12-5（P0 结构） | 一次性生成链标记 + 路径可移植（原指向已不存在的工作树） |
  | 7 | `b7a6e04` | D08-18 | 新建内容写变更日志（他端 pull 才有源） |
- 🛡 **门禁口径**：全程 `review_agent`（快/全量）无 CRITICAL；新增测试 **68 例**（11+16+16+5+14+3）；两处**源码级反漂移断言**（存储键白名单 / 4 条主链不得直连 dashscope）与一处 **真实镜像构建取证**（D07-1）。
- ⚠️ **如实标注（未做）**：客户端编译门项（`D10-10`/`D08-4`/`D07-7..10` 等）、凭证/实网项（微信客服 `openid→unionid` 解析、微信侧「找」回复、`D09-4` 真凭证复验）、产品决策项（`D10-8/9`、`D07-12`、`D02-9`）、候审项 —— 见 spec §4 末清单，**不得视为已完成**。
## ✅ 第十三轮 · 用户四项产品决策「全同意」后落地（2026-09-25 晚）

> 拍板入口：`docs/决策台账.md` §5.11（含选项对比）+ §5.11 拍板结果（逐条落地与提交）；本节只记速查。

| 批次 | 提交 | 决策项 | 落地 |
|---|---|---|---|
| 8 | `000309f` | D10-10 | 客户端护栏默认值由**放行改拒发**（`guardrail` 缺失不再当"已通过"）；HBuilderX 冷编译 63224ms + 增量 34432ms |
| 9 | `3137132` | D02-9 半 | `.heif → image/heif` MIME 失真修复 + "受理白名单 ⊆ MIME 表"机器断言 |
| A | `58e2a71` | **D10-9（C+D）** | 软话题检测器"没跑通"不再当"内容正常"：`DetectionResult.ok` + `detect_event_sensitive_status()` + `sensitive_status="待复核"`（主动提及路径跳过，入库/检索不变）；软表扩 20 个口语词；mock 模式视为可用 |
| B | `ce71eb7` | **D10-8（B+C）** | 新增 `llm_ops/output_guard.py` + 四条生成链接线（照片描述/事件标题/画像开放值/对话回复）；对话固定过 LLM 级、照片 10% 确定性抽样（成本 3000 次/天 → 约 300 次/天）；新错误码 CHAT_004 |
| C | `56dac34` | **D07-12（B）** | 画像**真删除**端点 + 客户端接线 + 弹窗文案改真话（原承诺删云端、实际只清本地）；保留保护性敏感话题并如实回报 |
| D | 本批 | **D02-9 剩余** | 以**库内实测分布**定：`.gif` 不支持并删不可达条目；HEIF 族保留（194 个 `.heic` 在用） |

- 🐞 **过程中被抓到的两处自身缺陷**（均已登记 lessons）：① 我自己在 `event_merge` 复用变量名 `verdict` ⇒ 归并恒判 split（新测试断言"不阻断归并"当场抓到）；② 契约两处登记面只同步了 `openapi.json`、漏了人读的 `OpenAPI契约.md` 表 ⇒ 轴 1 报"同路径方法不一致"。
- 🛠 **环境**：HBuilderX 中途退出 ⇒ 由 CLI 拉起重启（冷编译 ✅）；Docker 引擎中途停止 ⇒ 拉起 Docker Desktop 恢复 redis/qdrant（否则 pytest 连接失败）。
- ⚠️ **未验证（如实标注）**：无真机（`adb devices` 空）⇒ 客户端改动仅到"编译 + 产物取证"级；画像清除按钮的真机点击链路未目视。

## ✅ 速查卡 · 2026-10-04 · 首版内测 APK 出包成功（C3 挂起项全部收口）

✅ **产物**：`deploy/download/apk/yishu-beta-latest.apk` 28,021,436 字节 = 26.7 MB，sha256 `9C67C78C…FCE2`（`.gitignore:40 *.apk` 已忽略，不入库）｜`com.yishu.guanghua` versionCode100/0.1.0，minSdk24/targetSdk34，**单 ABI `arm64-v8a`**，签名 v2+v3，`apksigner verify` **退出码 0**。
✅ **地址卡点解冻**：`cloudflared tunnel --url http://127.0.0.1:8010` → `https://metadata-bacon-most-represent.trycloudflare.com`，`config.uts:PROD_BASE_URL` 换址后**前置门复跑全绿**（0 FAIL，1 WARN＝https 下仍留 `usesCleartextTraffic`，上架前回收）。公网回探 `/healthz`＝真 JSON、`/docs`＝"忆述光华 API" Swagger（**非** 8010 抢占那种 200+裸"404" 桩）。
✅ **§七 四项尸检**：图标 6 档密度均指向**真实 res 文件**（`res/_J/mS/ly/hW.png`）⇒ **C3 §二"图标仍为默认"残余风险已消除**；签名 MD5/SHA1/SHA256 **三项与 §五 登记全对**；`RECORD_AUDIO` 落地，且 `FOREGROUND_SERVICE`(+`DATA_SYNC`)/`RECEIVE_BOOT_COMPLETED`（**D-19/D-18 修复项**）**已在包内**。
🔧 **CLI 关键发现**：`pack --config` 的 JSON 必须**「嵌套 + 原生类型」**（`android.*` 为真嵌套对象；布尔须原生 `true`，给字符串 `"true"` 会报 `参数 json 类型为boolean 值必须为true或false`）。错格式的报错是 DCloud 通用误导文案 **`打包参数无法解析，请关闭电脑上安装的加密软件、杀毒软件等软件后`**——**与杀毒软件无关**。口令必须走 `--config`（命令行会进进程列表/CI 日志），配置**放仓库外 + 用完即删**（已删）。
🛠 **环境实况 4 处与既有文档偏差（均实测）**：① Docker 29.4.2 **compose 插件不可用**，独立 `docker-compose.exe` 是 **v1 不认顶层 `name:`** ⇒ 按 compose 同参数 `docker run` 起 Redis（`noeviction`/320MiB/384m/只绑回环）② **PG 未起容器**：本机**原生 PG 17.10 已占 5432**（`deploy/README.md` §8.2 早已登记），`yishu` 库 44 表 + `vector` 扩展齐备 ③ Qdrant 沿用无挂载裸容器但**内含 9 个真实 collection**（`yishu_contents`/`yishu_test_rag`）⇒ **检索有数据非空索引** ④ 工程此前**未导入** HBuilderX，`cli project open --path` 后可用。
⚠️ **如实登记未证实项**：① **安心打包是否真生效无法从 APK 反证**（传统打包产物签名同样是自有证书；CLI help 标 `--safemode` "仅适用于 uni-app 项目"而本项目是 uni-app x）② 真机冷启动目视 + 端到端联网**未验**（无设备）③ 下载页二维码仍占位。
🚨 **临时地址口径（务必知悉）**：隧道地址一改（cloudflared 重启）**已分发 APK 立刻连不上后端**（"所有页面全空且不报错"，本项目最贵失败形态）；依赖本机常驻（Docker Desktop＋native PG＋`yishu-redis`＋uvicorn＋cloudflared）⇒ **服务器到货后必须按 `ONE_SWAP.md` 重出包，旧包不会自动恢复**。
📌 同日另两件事：① **自有证书交接给同事**（台账 2.23 / 证书文档 §九，含"传统打包会传证书须选安心打包"取证与风险更正——此前"泄露会被顶掉"表述有误，Android 强制同签名才能覆盖升级）② **三天后换证**（触发条件：上架前 / 参与超约 10 人 / 疑似泄密）。
## ✅ 速查卡 · 2026-10-08 · 收尾批：合并远程 + W5 删企微链 + W6 legacy 表清理 + W3 主题映射

✅ **合并远程**：origin/develop 前进 14 提交（服务器容器化拓扑含 Dockerfile.agent / CI 建库修复 / RAG 基线）已合并 c41f469，冲突仅 lessons.md（append/append 双侧保留）｜合并后 agent 167 passed + backend 漂移守卫/微信套件 46 passed。
✅ **W5 删链**（df97cb3）：agent 企微智能机器人链四文件 + wecom-aibot-sdk + WECHAT_BOT_*/REVIEW_* 配置 + wechat_integration.md 整体删除；企微唯一入口=backend 微信客服（代码完备只差填配置）。台账 2.25。
✅ **W6 清理**（6e014ca）：迁移 b7c8d9e0f1a2 幂等 DROP 11 张零引用 legacy 表（真库实测全部 0 行）；schema.sql 同步 38→27；drift 守卫白名单 13→2（保留 profile_l2_evidence / finetune_jobs）；conftest 清理链收敛。台账 2.26。
✅ **W3 映射**（cd4f79f）：ContentCreate 加可选 tags（仅 source=agent 落库 tags_json）+ 管线打标改 merge_tags 合并语义（防预置主题被 LLM 覆写冲掉）+ agent 镜像发 body.tags——App 详情页 chips 从此可见 AI 打的主题。openapi 快照同步。台账 2.27。
✅ **验证**：agent 169 passed / backend 1004 passed 零失败；docs/决策台账.md 补 2.25/2.26/2.27；10-04 出包批 5 文件已先期独立入库（7bcb9a9）。
⚠️ **push 归用户**：本地 ahead 18+，验证绿后由用户自行 git push（台账 2.22 纪律）。

## ✅ 速查卡 · 2026-10-09 · 对话域收尾：SSE 流式 + 结构化回复（AG6 余项）

✅ **任务一 · 流式**：agent `POST /v1/chat/stream`（SSE：`status`/`delta`/`tool`/`replace`/`done`/`error`；流式源 `agent.stream(stream_mode=["messages","updates"])`，校验仍在流之后）｜backend `POST /api/v1/chat/messages/stream`（推**累计全文** preview + 逐段过**规则层**护栏、命中即中断不外泄 + 终稿仍走 `deep=True` 且不落库不返回）｜client `chat_api.sendChatMessage` 改走 SSE（`enableChunked` + `onChunkReceived`，分块 ArrayBuffer 自解 UTF-8；`success` 整段兜底）→ TabAi typing 气泡逐字（工具阶段显示"正在翻你的记忆…"）。
✅ **任务二 · 结构化**：agent `build_reply_meta` 从 `save_memory` 的**工具结果**派生 cards/chips（duplicate/失败一律不产卡）→ backend `kind=cards` + `payload` 落库 → 客户端记忆卡横滑组 + chips（img 空串跳过图片、卡片组保留一行正文引导）；历史回填同带 cards/chips。
📊 **验证**：agent **185 passed**（新增：事件序/整段替换/不可重试/结构化派生/端点帧契约）｜backend **1017 passed 4 skipped 0 failed**（覆盖率 85.52%；新增 10：SSE 帧契约/预览不泄漏/终稿拦截/提前结束不落空回复/越权不调 agent/结构化/适配器 done 守卫）｜**全量门禁 `review_agent --full` 绿**（syntax 473 files / lint / secrets / structure / audit_axes 无 CRITICAL / env_template / openapi_snapshot / tests 全过）｜客户端**编译成功**（16 页，2 条 CSS warning 属既有他组件）｜联调实测（**非 A 级**，无三要素）：agent 直连首帧 39ms、首个正文 token 2057ms、done 2604ms；backend 端到端 status 38ms / 首 preview 1295ms / 65 preview 帧 / done 2449ms；结构化 `kind=cards` 1 卡 2 chips（非流式与历史端点同形）。
🧹 **顺带修两单存量失败**（与本批无关但卡门禁，已入 lessons）：`test_generated_output_guard` 两例（本地假 Result 类缺 `meta` + 第 3 参名写成 `thread_id`，10-08 改签名后即红无人发现）→ 改回真实 `AgentChatResult`；`test_amap::test_get_place_dev_mock_fallback`（geo_cache 有 30 天内真实缓存行 ⇒ 走缓存命中而非 mock 回退）→ 加 autouse 前置定向清理。联调残留数据已清理（4 个冒烟用户 + 65 行 agent checkpoint）。
⚠️ **真机三要素待补**：执行到真机步时 USB 设备掉线（`adb devices` 空，重起 adb server 仍不可见）⇒「≤1.5s 首字 / 护栏拦截无预览泄漏 / agent 宕机不伪造」三条**无 A 级证据**，登记 `docs/决策台账.md` §2.30（**如实标注，不算完成**）。⚠️ 首字延迟由 LLM TTFT 支配（实测 1.3~2.1s，百炼 thinking 开启时更晚）⇒「≤1.5s」是贴边指标，观感兜底 = 立即 `status` 帧 + 工具态文案。
🧯 **踩坑两条（已入 `docs/lessons.md`）**：① Starlette 把同步生成器的每次 `next()` 派发到线程池（每次新 contextvars 快照）⇒ `request_context.set` 不跨 yield 存续、`reset_request_id` 抛"different Context" → 改为「整轮 agent 跑在一个工作线程 + 队列，生成器只格式化」；② 5.24 的 dts 里没有 `enableChunked`/`onChunkReceived`/`TextDecoder`，但**编译器实测接受**（30 行探针法）⇒ 平台能力以编译/真机实测为准。
📌 **本批边界**：未碰 `client/` 其他域与 `backend/` 其他域；`docs/交接_流式输出与对话UI_20261009.md` 的工作区改动（用户改写为纯文本）**未动**。openapi 快照已重导；决策登记台账 §2.28/§2.29/§2.30。

## ✅ 速查卡 · 2026-10-11 · harness/门禁系统性更新 + 「新包可跑」修复（环境漂移根治）

✅ **根因（新包全站不可用）**：`client/utils/config.uts` 环境三件套随代码漂移——9-23 为 `ENV='prod'`/`REAL_DEVICE_HOST=''`，10-09 真机联调改成 `'dev'`/`'localhost'` 后**随提交入库**（commit `c356781`「壳内空态重构」捎带），出包时忘改回 ⇒ 正式包内 `getBaseUrl()` 返回 `http://127.0.0.1:8010`（手机自己的回环地址）⇒ 所有接口失败、每页取不到数据，表现为「各页面数据流被切断」。**根治**=运行时判据 `isDevCarrier()`（按包名识别 HBuilderX 开发载体）：打包产物**一律不允许**走 dev 地址，即便 `ENV` 误留 `dev` 也强制走 `PROD_BASE_URL`。登记 `docs/决策台账.md` §4.18。

✅ **固定地址出包链（本批新建）**：`scripts/dev/tunnel.ps1`（隧道抽象：ngrok 静态域名 / cloudflared）+ `scripts/dev/write_base_url.ps1`（三件套一键回写，无 BOM + 交付清单）+ `scripts/dev/start_all.ps1` / `status.ps1`（服务栈幂等起 + 全栈状态一览，**实测全绿**）+ `scripts/dev/pack.ps1`（出包链）。

✅ **解阻塞**：2026-10-11 早先本人把 `trycloudflare.com`/`ngrok*.app` 判为「禁止出包」⇒ **卡死既定隧道方案**。已按「地址是否固定」分类：固定地址隧道（ngrok 静态域名）**合法放行**，仅**临时隧道**默认拦、`preflight -AllowTunnel` 显式放行并打印时效提醒。

✅ **门禁升级**：新增 `scripts/client_compile_gate.py`（uni-app x 编译门，实测 44.7s 通过；HBuilderX 已运行时 cli 走 IPC 拿不到日志 ⇒ 改文件重定向 + 产物时间戳双判据）并接入 `--full` 与出包前置门；`check_secrets` 修**整体漏扫 `client/` 的盲区**（`_skip_path` 误复用）；接入孤儿脚本 `audit_security`（按域区分：密钥/传输/存储阻断，备份新鲜度只告警——本机 dump 已 421h 超期，登记待办）；新增 `port_consistency`（端口口径一致性）与 `harness_state`（STATE.md 新鲜度，WARN 不阻断）。

✅ **state 全面改造**：新增 `STATE.md`（唯一「当前状态」）；`AGENTS.md` 状态节降级为指针 + 补代码主干小节 + 删死引用 + Startup/Verification/门禁章节对齐实现（补 4 轴与退出码 2）；`progress.md` 删 08-29 速览并改「以最后一条为准」；`feature_list.json` 加策略字段（M0→blocked、F9→deprecated，其余**不臆断**）；`session-handoff.md` 重写；`init.ps1`/`init.sh` 对齐并加状态漂移软告警。

✅ **端口口径统一**：backend `8010` / agent `8300`；`scripts/e2e_agent_chat.ps1` 与 `scripts/realdevice/r2_4b_verify.ps1` 的历史 `:8000` 已改 `:8010`；`8399` 明确为一次性本机覆盖值（非规范）。

## ✅ 速查卡 · 2026-10-11（第二轮）· 交叉核验修复：把「假绿」逐个摁掉

派 `code-explorer` 对本批改造做只读交叉核验，抓出并修复 **10 项"声明已改、实际半改"**——
这类问题的共性是**现有门禁自己发现不了**（不是恒红，而是**假绿**），比报红更危险：

① 🔴 **全量门禁仍漏扫 `client/`**：`_scope_files` 里 secrets 候选清单用的还是 `_skip_path`
（含 `client`），上一轮只修了快模式的 `check_secrets` ⇒ `--full` 下 `.uts/.uvue` 硬编码密钥依旧放行。
**已改为 `_skip_path_for_secrets`**。
② 🔴 `scripts/e2e_agent_chat.ps1` / `scripts/realdevice/r2_4b_verify.ps1` 的端口是**参数数组**形式
（`'--port','8000'`），上一轮只替换了冒号形式（0 命中）⇒ 脚本必然起在 8000 却探 8010。已按字节统一 8010。
③ 🔴 **`auth.uts` 的登录 / 刷新 / 登出三个请求完全不带 header**，`audio_player.uts` 自拼头
⇒ 固定地址（ngrok）下会收到**拦截页 HTML**，表现为「装了却进不去 / 音频无声」。
新增**零依赖**底层模块 `client/utils/http_headers.uts`（`commonHeader()`）破解
`api.uts → auth.uts` 的反向依赖约束（auth 不能 import api），四处全部收敛；`api.uts` 的
`buildHeader()` 也改为复用同一份定义（单一来源）。
④ 🟠 `scripts/dev/pack.ps1` 四项尸检/投放此前**打印 FAIL 却 `exit 0` 且照样投放**
⇒ 加硬失败闸门（签名无效 / 权限缺失 / 包内地址不符 ⇒ 立即阻断、不投放、退出码 1）。
⑤ 🟠 `check_port_consistency` 的 agent 子检查因**大小写**永不生效（`config.py` 是小写字段）
⇒ 改正则 + `re.IGNORECASE`。
⑥ ⚪ 客户端整洁性：`play_content.uts` 死 import `request`；`api.uts` 两处 `downloadFile` 误带
`application/json`（与自家 docstring 口径不一致）。
⑦ ⚪ harness 自洽：`session-handoff.md` 仍把 `AGENTS.md` 当数字源（与 STATE.md 唯一性冲突）、
`AGENTS.md` Startup 序号重复「7.」、两个新 skill 未登记进 skills 清单、`docs/README.md` 未登记 `STATE.md`。

**验证**：客户端编译门 **63.4s 通过**（含 `http_headers.uts` 新增与 auth/audio/api 改动）；
`python scripts/review_agent.py --full --skip-tests` **12 项全绿**（含新增 4 项）；
harness 外部审计 **76 → 100/100**。

## ✅ 速查卡 · 2026-10-12 · 固定地址出包链跑通（第二版内测 APK 已投放）

✅ **浏览器代领（替代手工）**：本机没有标准 Chromium（只有非标准路径的 Tabbit），autoglm relay 不认它。
改走 **Tabbit 自带的 LocalAgent**（`%LOCALAPPDATA%\Tabbit\LocalAgent\bin\tabbit-cli.exe`，Playwright 运行时）：
`create` → `nodejs --task X --request-id Y`（stdin 喂 JS，**Windows 用 `Get-Content -Raw -Encoding UTF8 | & $cli`**，
cmd 重定向会报"文件名语法不正确"）→ 领到静态域名 + authtoken → `finish`。
**这条路以后可复用**：任何"需要用户已登录的网页操作"都能让 Agent 自己干，不必再让人手工。

✅ **固定地址打通**：静态域名 **`coleslaw-absence-harvest.ngrok-free.dev`**（注意后缀是 **`.dev`**，
不是代码/文档里原先假定的 `.app`——ngrok 换过后缀）。`ngrok config add-authtoken` 已配；
`tunnel.ps1` 起隧道成功（本机管理 API 4040 抓 URL）。

✅ **端到端出包链一次跑通**（这是本轮的真正目标）：
`tunnel.ps1`（static 模式）→ `write_base_url.ps1`（三件套切出包态）→ `preflight_pack.ps1 -AllowTunnel`
（**8 节全绿**，含新增的「固定地址隧道 · 已与 .tunnel-url 核对，模式 static」判定与客户端编译门 43s）
→ 云打包（**类型＝Android 自有证书**）→ 下载 26.8MB → 尸检（签名 SHA256 `cfb43629…22f2`
**与 `docs/图标与签名证书_20260921.md` §五 登记值逐字节一致**；四项权限齐备）→ 投放
`deploy/download/apk/yishu-beta-latest.apk`（旧包已备份）→ 回填下载页（26.8MB / 2026-10-12）。

✅ **修掉三个"自己写的东西伤自己"**（都在本轮实测暴露，已修并入教训台账）：
① **脚本化改 .ps1 丢 BOM** ⇒ PowerShell 5.1 中文乱码 ⇒ 语法错误（tunnel.ps1 报 Unexpected token）；
② **`pack.ps1` 自锁**：§1 编译门唤醒 HBuilderX，§2 又要求它"5 秒 CPU 不增长" ⇒ 必判自己忙 ⇒ 改轮询等待；
③ **`pack.ps1` 完成误判**：正则匹配裸「打包成功」撞上提示语「打包成功**后会自动返回**下载链接」
⇒ 刚提交云端就"完成"退出 ⇒ 改只认「安装包下载地址」。另修 SHA256 静默空值。

✅ **新增"隧道模式"记录**（`deploy/.tunnel-mode`）：光看域名后缀判不出"重启会不会换址"
（`ngrok http 8010 --url=<域名>` 固定 vs 不带 --url 得随机地址，形态一样；后缀还换过 `.io`→`.app`→`.dev`）
⇒ `tunnel.ps1` 记模式，`preflight` 读模式+比对地址做准确判定。

⚠️ **遗留（真机验收硬项）**：**ngrok 免费版拦截页**（`ERR_NGROK_6024`）实测存在——带浏览器 UA 的请求
会拿到警告页 HTML，带 `ngrok-skip-browser-warning` 头才拿到真响应。API 已统一带头 ✓；但 **`<image>`
无法加自定义头**，只能指望 Android 原生 UA（不含 Mozilla）放行。**装包后第一件事就是看图片是否正常**；
若全裂，改媒体走 `uni.downloadFile({header})` 或换 named tunnel。

---

## 2026-10-14 · 接线缺口与性能根因修复（批次 0~3）

**触发**：真机体验反馈「Agent 模块诸多前后端接线未完成；客户端定义的多模态上传按钮未接线；
拍照上传定位未起效；UI 流畅度需深度优化」+「都要找到深层次根本原因」。

**方法**：先做四路**只读**专项审计（门禁体系 / 后端接线 / 客户端 UI 性能 / agent 三方对账），
把 **47 条带行号证据**落盘 `docs/审计_接线缺口与性能根因_20261014.md`，再按**根因族**分批修——
不逐个症状打补丁。

✅ **批 1（`8c5a702`）静默降级显性化**：新增 `agent/src/yishu/degradation.py`（线程安全降级计数 +
告警）与 `backend/app/core/diagnostics.py`（可选令牌指纹）；镜像/RAG 的 `if not token: return` 不再
无声（其中一处**连日志都没有**）；`agent.health()` 首次有调用方（`scripts/dev/health_probe.py`，
三态退出码）；`status.ps1` 增「跨服务令牌对账 + agent 可达」一节；agent 测试 185 → **194 passed**。

✅ **批 2（`b8d57ac`）照片定位端到端**：`RecordSheet.savePhoto` 原把经纬度**硬编码 null**（三个提交点
唯独照片不带地点）⇒ 改读定位单例；补 `isHighAccuracy`；**坐标系统一转换**（新增
`services/external/gcj02.py`，`amap.get_place` 单一转换点——此前 WGS84 直接喂高德，偏 **300~700m**
且不报错，实测 481m/555m）；EXIF GPS 兜底下沉为 `services/photo_exif.py`（顺带解决 API 文件越棘轮阈值）。

🔴 **顺带修掉一个「门禁假通过」（重要，影响所有 client 改动）**：`scripts/client_compile_gate.py`
的产物旁证用 `time.monotonic()`（量级 1e5）与文件 `st_mtime`（Unix 纪元 1.7e9）比大小 ⇒ **恒真**；
叠加 `cli launch --compile true` 在 HBuilderX **未启动**时**根本不编译**（只打印「未检测到已打开的
HBuilderX」）⇒ HBuilderX 未启动、产物是两天前旧件时门禁仍报 `ok`。已修：墙上时钟 + 识别该拒绝语
（按环境错误报）+ 调用前 `cli open` 自动拉起。**教训：凡"用副作用旁证成功"的判据，必须同基准比时间
且配一次负向探针。**

✅ **批 3（`2881269`）照片分类端到端**：`savePhoto` 原只**清空** `manualLabel`、从不提交（文字/语音
两个提交点都提交了）⇒ 保存时逐张提交；删掉「默认选中首项 + AI 已预选」的**假状态**；契约放宽
`CorrectionCreate.text` 可空（空文本**跳过向量化**、仍写日志并回写权威分类——不塞假文本污染层①向量库）；
`submitCorrection` 增 `contentType`（照片 `photo` / 语音 `voice`；此前硬编码 `text`）。

⚠️ **同批核正两处台账声明**：① §7.3「图搜客户端零接线」**已过期**（`TabSearch.uvue:11/388` 已接线，
以 §7.8 为准）；② 新增 §7.17 记「照片分类被静默丢弃 + 假预选」。

📌 **未做完（有前置条件，不做无验证的改动）**：蜂窝省流上传五步（属上传管线，按 09-23 纪律须
「编译门 **+ 真机验证条件**」）、`attachments` 契约三层（须三端同改 + `uni.chooseFile` 编译探针）、
ShareSheet（须真机验"保存到相册"）。

**state 刷新**：`STATE.md` 已更新到本日真相（三个头号根因 + 下一步 + 三条阻塞）；`feature_list.json`
登记「10 条 in-progress 是**如实**状态，不得以改状态消除 WARN」。
## 2026-10-12 · 后端 B-1 schema 漂移修复（验证中）

- 用户拍板：13 张无 ORM 表中补齐正在使用的 profile_l2_evidence、finetune_jobs；其余 11 张退出新建库 schema。已有库的旧表与数据保留。
- 已实现：ORM 补 2 表与 34 处 server_default；新增安全增量迁移；空库 Alembic 从 ORM 建库并登记 head；init_db.py 改用 Alembic；漂移脚本对比 ORM 与空库 Alembic，默认值纳入阻断。schema.sql 删除退休表 DDL。
- 已验证：空库 alembic upgrade head、alembic check 成功；漂移检查 ORM 32 表 / Alembic 32 表、BLOCKING 0 / INFO 0；隔离临时库从既有 `d9a0b1c2d3e4` 版本升级成功，用户行和旧 audit_log 行保留，2 张在用表存在，默认值与 head 正确；ruff、compileall、git diff --check 通过。
- 回归：`test_ba1_fields.py::test_stats_daily_summary_total_bytes` 1 passed；`pytest --collect-only` 成功收集 991 项；快速 `review_agent.py` 通过。按授权仅在 D 盘 `.venv` 补了 qdrant-client、torch、sentence-transformers、defusedxml、cryptography、Pillow 等缺失测试依赖。
- 全量门禁未通过，故本特性仍为进行中：`review_agent.py --full` 的主 pytest 段 600 秒超时；Qdrant 返回 502，HF 模型缓存不可用，SetFit 缺失；ruff 0.17 对 61 个本次未改文件报 151 条 UP017。审核脚本另有“任意缺模块误称 pytest 未安装”的诊断缺陷，已修判据但尚未重跑全量。Windows 本机无 WSL 发行版，`bash ./init.sh` 无法启动；PowerShell 等价 harness 文件检查已通过。不得据此宣称全量验证完成。
- 用户要求的单次加倍重试（2026-10-12 17:07 +08:00 报告）：仅在进程内把 `test_agent` 每段超时从 600 秒改为 1200 秒，设置 `NO_PROXY=localhost,127.0.0.1,::1`，仓库默认值未改。主 pytest 仍在 1200 秒超时；API 冒烟 healthz/auth-security/dedup-409 通过，text-journey 搜索未命中、photo-journey 缺测试照片、timeline-structure 空集合失败；research 通过。报告 `.cowork-temp/test-report.json`：`blocking_sections=[pytest,api_smoke]`、`failed_tests=[]`（超时没有用例名）。本轮日志显示 BGE-M3 缓存缺失、SetFit 未安装、HF 下载不可达；全量仍未通过，不再重跑。
- 任务书逐条复核：空库自举、漂移 0、默认值覆盖差 0、人工表清单退场均达成；现存版本化库的隔离迁移已验。但任务书建议的“自包含初始迁移”未按字面实现（采用 `env.py` 空库 ORM 自举），无 `alembic_version` 的非空旧库被安全拒绝而非自动迁移；任务书点名的两份旧新人文档未回写（当前只新增仓库内 `docs/B1_数据库建库与迁移.md`）。因此不应宣称任务书全部收口。
- 用户明确要求将上述阶段性代码与未完成原因提交并推送到 `develop`；本次推送是进度留档，不改变 `feature_list.json` 的 `in-progress` 状态或全量门禁结论。
- 推送前 `git fetch origin develop` 发现远端前进 16 个提交，其中 `3bdae67` 已清理旧文件的 UP017、`fd4c6da` 已钉 Ruff 版本；上述 Ruff 失败是本地旧基线测试时的历史证据，同步远端后不再按“待 B-1 修复项”归属。pytest 1200 秒超时和 API 冒烟失败仍未解决。
- 本次推送结果：B-1 的 26 个文件已选择性暂存（未含工作区原有 `.gitignore` 改动）；首次快速审核因未激活虚拟环境而找不到 `ruff`，激活后代码检查均通过，已按门禁要求登记教训。但登记后的 `git add docs/lessons.md` 写入 `.git` 所需的提权请求被拒绝，无法完成复验、提交、合并远端 16 个提交或推送。当前 `develop` 仍仅在本地工作区，GitHub 上未收到本轮改动。

## 2026-10-15 · 合并 develop + 功能接线 + 真机 6 修 + 产品方向重定（harness 同步）

**本日收尾**：`STATE.md` 已更新到本日真相（唯一状态来源）；决策细节落 `docs/决策台账.md` §4.20 ㉓~㉘；本节只记流水。

- 合并 `origin/develop`(573b33b) ⇒ `bb28602`：14 冲突**逐块**解决（非整文件 ours/theirs）+ `alembic merge heads`（两边各加一条迁移）+ 修远端 UP017 机械迁移留下的**同型错**（`trash.py` / `contents/__init__.py` / `correction.py` 的 `timezone` ⇒ NameError）；49 测试 / 编译门 / 门禁全绿。
- `backend/sql/schema.sql` 取舍**核实**（用户质疑驱动）⇒ `efdc20c` + 教训 `3d13fb8`：表列 27=27 **零差异**、我方改动全在、`ci.yml` 自述一致 ⇒ 取远端正确；**但**漂移清单因此过期（两张表已被上游 B-1 补模型）⇒ 守卫判红、清单清空。
- 功能接线：**时间胶囊闭环** `58c22a7`（列表/开启/撤销；原"封存是单程票"，且惰性到期扫描本就靠客户端 GET 触发）；**微信绑定 unionid 对齐** `3301643`/`671f685`/`224aa59`/`0b6447b`（授权登录即建绑定 + 客服 openid→unionid 解析 + 客户端授权优先/绑定码兜底 + 销项 `PATH_AUTH_WECHAT` 虚假豁免）。
- 出包与投放 `d1d4de4`（SHA256 `B4A6D4B5…32C2`）；⚠️ **该包不含本日后续 4 个修复** ⇒ 出新包前需重跑端到端。
- **真机反馈 6 修** `b3e0212`/`c4311a6`/`9cfe2c8`/`f94fcf6`：搜索清空不复位（`clearKeyword` 是死代码）/ 微信绑定点不动（`uni.login` 同步抛错 ⇒ Promise 静默卡死）/ 设置回环（我引入的）/ AI 流式 DSML-JSON 泄漏（单点剥离 + 10 条正反向不变量）/ 上传失败无日志 500 + 时间轴失败态与真空分离 / **搜索索引时窗**（刚记的搜不到；含"精确命中提升是死代码"）。
- **产品方向重定**（grill 三轮，用户逐条同意）：时间轴改 **entry 流** + 「今天」锚点 + 记录后**立刻可见**（时间轴读 `contents`）+ **回顾位**（那年今日/每日回顾）+ **搜索形态重做**（描述式 + AI 回答卡 + 用户维度筛选 + 可解释 + 历史）+ 隐私措辞补「时间轴」+ **如实不宣称多模态语义聚合**（无真视觉塔）。
- **门禁三轴各拦一次，均已处置**：`env_template`（新增 config 字段 ⇒ 同批补部署模板）、`structure`（`TabSearch` 813>800 ⇒ 显式申请基线，附 reason/target）、`lessons`（前次失败 ⇒ 登记教训）。
- **自我纠错两处**：引用了不存在的样式类（等于偷偷新增视觉元素）⇒ 改回既有 `ui-hidden`；在 except 链尾插分支时**吃掉两个端点的 return** ⇒ ruff F841 当场抓到。
- 接线审计工具 `scripts/audit_client_wiring.py` 沉淀（含 `--selftest`）；判据校准：初版 32 条"疑似无接线"里 **31 条假阳性**（"一行委托"写法 + 排除词缺词边界）⇒ 收敛到 0。

- 后续授权后已完成推送：快速审核复跑通过；B-1 阶段性提交经变基接到 `origin/develop` 的 16 个新提交之后，`scripts/init_db.py` 文件开头冲突已解决且语法、ruff、diff 检查通过；`573b33b` 已由 `git push origin develop` 推送到 GitHub。全量门禁仍未通过，B-1 仍为 `in-progress`；工作区原有 `.gitignore` 的 `/infra/` 忽略规则已恢复且未进入提交。
- 上条推送成功记录拟单独提交时，最新 `develop` 的快速门禁报 `audit_axes` 令牌 hex 字面量基线 67→70：`TabSearch.uvue`、`TagEditPanel.uvue`、`favorites.uvue` 各增 1，均非本次 B-1 修改。故这条收尾记录暂留本地，未再提交或推送；已推送的 B-1 主提交 `573b33b` 不受影响。

## 2026-10-15 · B-1 全量验证修复

- 已执行 `git fetch origin develop`：本地与远端均为 `573b33b`（领先/落后 `0/0`），无需合并。
- 修复全量门禁的实际阻断：API 冒烟自动生成测试照片；Windows 的 PostgreSQL/Qdrant `localhost` 连接优先 IPv4；全量语法扫描只检查 Git 可见文件，避开忽略的模型缓存；Ruff 使用当前 Python 环境；修正数据库集成测试中写死的旧库名；恢复三个客户端输入控件的令牌审计基线。审核运行时保留超时输出和测试进度，便于定位。
- 本机补齐 BGE-M3 缓存、项目依赖 `openpyxl`/`cos-python-sdk-v5`/`webrtcvad-wheels`，Ruff 对齐项目钉住的 0.16.8；当前测试库安装 `vector` 扩展。上述依赖/缓存/扩展为本机环境操作，未提交仓库。SetFit 与外部 API 凭证仍未配置，测试按现有降级路径通过。
- `review_agent.py --full` 于 18:12 +08:00 退出码 0：语法 396 文件、lint、密钥、结构、跨轴审计、环境模板、OpenAPI 快照、pytest（主套件与 RAG 分组）、API 冒烟 6/6、research 全通过；覆盖率 85.81%（门槛 60%）；`.cowork-temp/test-report.json` 的 `failed_tests=[]`、`blocking_sections=[]`。`init.sh` 经 Git Bash 运行通过；本机 WSL Bash 仍不可用。
- B-1 保持 `in-progress`：任务书建议的自包含初始迁移、无版本号非空旧库迁移与指定旧文档回写尚未收口。此次全量失败根因是测试数据、依赖及本机连接配置，不是 B-1 schema 真值缺失。

## 2026-10-15 · 接入队友最新 develop 并复验 B-1 修复

- `git fetch origin develop` 取得远端 `401b03b`：自 `573b33b` 起前进 78 个提交，涵盖 Agent、微信绑定、检索、客户端与门禁。把本地修复提交变基后为 `09a26f4`；11 个文件重叠，6 个文件有文本冲突，已逐块保留双方有效改动。百度 OCR 常量误报由队友先修，未重复提交；三个客户端输入同时保留新键盘/搜索行为和颜色令牌修复。原有 `.gitignore` 的 `/infra/` 本地改动已从暂存恢复，未纳入修复提交。
- 死机后 Docker 未运行；恢复本机 PostgreSQL/Qdrant/Redis。Windows 系统代理使 Python HTTP 客户端访问 127.0.0.1 得到 502（直接请求 200）；全量进程设 `NO_PROXY=127.0.0.1,localhost,::1`。旧 pytest 临时目录 ACL 异常，改用独立 `--basetemp`。定向 RAG、ASR 均通过。
- 队友新增“微信登录即建绑定”后，一条认证测试的手工 teardown 漏删绑定子行、触发外键错误；改为复用 `cleanup_user` 公共清理链，认证定向测试通过。
- 最终 `review_agent.py --full` 于 22:22 +08:00 退出码 0：语法 444 文件、lint/密钥/结构/契约/安全审计/聚合等价性、pytest 主套件与 RAG、API 冒烟、research 全通过；覆盖率 85.34%，`failed_tests=[]`、`blocking_sections=[]`。本机缺 HBuilderX CLI，客户端编译轴为明确的降级放行；队友批次已有编译证据，当前冲突合并后的三个输入框未在本机重编译。
- B-1 仍为 `in-progress`，其尚未收口项不因本次门禁通过而改变；当前状态与下一步回源 `STATE.md`。

## 2026-10-16 · 视觉调用守卫缺陷修复

- `git pull --ff-only origin develop` 快进到 `5e824a9`；保留工作区原有 `.gitignore` 修改和用户新增的缺陷说明文件。缺陷来源：`docs/忆述光华_视觉调用守卫缺陷说明_20261016.md`。
- `backend/app/services/external/dashscope.py` 新增独立 `_vision_available()`，按非 mock 且有 `DASHSCOPE_API_KEY` 判断；`image_caption`、`embed_image`、`embed_text_in_vision` 改用此守卫，文本调用的 `_llm_available()` 保持按所配供应商判断。台账登记 §7.29。
- 新增离线回归，覆盖 DeepSeek 配置下“仅有百炼 key”能调用三个视觉入口、“仅有 DeepSeek key”三个入口均在 SDK 前拒绝，以及 mock 关闭视觉调用。定向套件 `test_llm_provider.py`、`test_image_search.py`、`test_image_tower.py` 为 **28 passed**（5 deselected）。
- 首轮全量门禁测试轴因本机默认 Pytest 临时目录权限与 HF 缓存位置报错；改用仓库内 `TEMP/TMP` 和已预热的 `HF_HOME` 后，失败的 5 个用例定向复验 **5 passed**，全量测试轴 `failed_tests=[]`、`blocking_sections=[]`。环境教训已登记 `docs/lessons.md`。
- 最终 `python scripts/review_agent.py --full` **退出码 0**：语法、lint、密钥、结构、跨轴、环境模板、OpenAPI、端口、安全、聚合等价、pytest/API 冒烟/research 均通过；覆盖率 **85.52%**。本机缺 HBuilderX CLI，客户端编译轴明确降级放行；本次没有改客户端代码。`pwsh -File ./init.ps1` 通过。
- 按部长缺陷说明的「自验」条件补验：测试进程配置 `LLM_PROVIDER=deepseek`、仅设置非真实的百炼测试 key、DeepSeek key 为空、`MOCK_EXTERNAL_AI=false`，先断言配置实际生效，再在 `backend/` 跑指定的 `test_image_search.py` 与 `test_image_tower.py`。结果 **17 passed / 5 deselected / 0 failed**；因本机 Pytest 默认临时目录无权限，命令附加 `--basetemp` 与 `-p no:cacheprovider`，不改变测试选择。此项为离线测试，未验证真实百炼账号调用。

## 2026-10-19 · 后端 B-2～B-5 新任务书与 B-3 第一阶段

- 保留用户已有 `.gitignore` 修改和未跟踪的新版作战手册，`git pull --ff-only origin develop` 从 `d1da8c6` 快进到 `dd89678`；`init.ps1` 通过。执行顺序另写 `docs/B2-B5_后端执行顺序_20261019.md`。
- B-2 本地 `requeue_job --dry-run` 成功（扫描 100 条候选）、`cleanup_job --dry-run` 成功（本次清理 0，23 条未到期）。这不是服务器 cron 验收，仍须 4 项业务 job + 1 项备份的 `crontab -l`、日志和重投实证。
- B-3 限定 `profile_sensitive.topic`，本机开发库 21 行、归一化重复 0、`evidence` 非空 0。实现随机 AES-256-GCM 加密、独立 HMAC-SHA256 盲索引、生产缺钥匙 fail-fast、ORM/API/回响/导出读写收口，并增补可 dry-run/续跑回填工具与 Alembic 增量迁移。两把随机内部密钥仅写入本机 Git 忽略的 `backend/.env`，未回显值或提交。第一次写入被 PowerShell 表达式拆行，迁移在校验前拒绝、版本仍为旧 head；修正后成功迁移至 `b3a1c2d3e4f5`，21 行密文/hash 缺失均 0，`alembic check` 无漂移。旧明文列依手册保留一轮，**B-3 仍未最终完成**。
- 隔离 PostgreSQL schema 的旧行迁移/服务回归通过；相关定向 **42 passed**，Ruff/语法检查通过。首次全量门禁因旧 schema 与系统临时目录 ACL 报错；设置仓库内 TEMP/TMP、已有 HF_HOME 且升级开发库后，第二轮全量测试轴通过，覆盖率 **85.53%**，`failed_tests=[]`、`blocking_sections=[]`；最终门禁只被 lessons 纪律拦下，已按脚本登记本次 PowerShell 密钥拆行教训。最终复跑结果见后续追加记录。
- B-4 代码复核：`moderate.py` 主链已接 `qwen_response_check`，`guard.ManagedDetector` 实为事件软话题补漏；其去留登记台账 §5.12 待负责人定。B-5 的 D/F/G 目录目前仅有样例，不能出真实质量结论。
- 登记 lessons 后最终复跑 `review_agent.py --full` **退出码 0**：语法 449 文件、Ruff、密钥、结构、跨轴、环境模板、OpenAPI、端口、安全审计、聚合等价、全量测试/API 冒烟/research 均通过；覆盖率 **85.53%**，`failed_tests=[]`、`blocking_sections=[]`。本机无 HBuilderX CLI，客户端编译轴明确降级放行（本次未改 `client/`）。复跑 `init.ps1` 通过。
- 首次本地 `git commit` 被 pre-commit **正确拦截为环境错误**：hook 固定调用 PATH 上的 `python`，当次落到系统 Python 而缺 Ruff/后端依赖。按纪律登记 lessons；提交进程改为把项目 `.venv/Scripts` 前置 PATH 后重试，不使用 `--no-verify`。

## 2026-10-19 · B-2 服务器定时任务准备

- 用户请求协助设置 B-2，并确认服务器尚未开通；未接触或修改任何远端 cron。现有 SSH 别名不能证明是项目服务器，连接也超时，不以此冒充部署证据。
- 核对当前生产选型为容器拓扑 A（`deploy/docker-compose.yml`）；`deploy/RUNBOOK.md` §5 补齐可安装的 4 条容器内业务任务 + 1 条 PG 备份 crontab 范本，含 `SHELL`/`PATH`、日志、北京时区核对和清理任务首次 `--dry-run`。静态核对为 5 条任务、4 条经容器执行、1 条备份、清理试运行 1 条。服务器开通后仍须核对路径/权限并实装、观察日志、验证失败任务重投。

## 2026-10-28 · W43 遗留项收口与 104 打包前置

- 检索 `docs/周报/2026-W43_开发C周报.md` 的“未完成/下周计划/手册缺口”，产出 `docs/parallel-dev-收尾/36_W43遗留项收口与104前置_20261028.md`，逐项区分已完成、104 待验和外部阻塞。
- D-15 按 2026-08-29 拍板修复：`services/events/sync.py` 的端侧 L1 同步统一写 `title_source="device"`；服务端真实用户编辑仍写 `user`；补 `test_event_sync` 落库断言，schemas/sql 注释同步。
- 修复记录面板蜂窝/离线 held 被误报为“上传失败”：`uploadBatch` 仍以空数组兼容原契约，调用方改为读取进度中的 failed 数；failed=0 时显示“已暂缓上传，连接 WiFi 后自动继续”，不再误报。
- 出包前置门全绿：ENV prod、REAL_DEVICE_HOST 空、PROD_BASE_URL 局域网地址、权限/图标/启动图/明文/真源/客户端编译均 PASS；`versionCode=104`，包名不变。
- PKX110 自定义基座预演：IN-01 主搜索 `output104`、IN-02 收藏搜索 `favorite104`、IN-03 标签 `tag104`、IN-04 正文 `writeprobe104`、IN-05 普通备注 `remarkprobe104` 均通过 OCR/EditText 双证据；ADB 无法稳定注入中文，最终 104 包仍要补中文人工截图。
- 回归：事件同步/事件操作/AB 场景 58 passed；语音/审核/fail-safe 74 passed；Ruff 通过；客户端编译门通过。后端进程在预演中曾异常退出，已用修复后的 `start_all.ps1 -SkipDocker -SkipAgent` 恢复 0.0.0.0:8010 并通过 healthz。
- `review_agent.py --full` 最终退出码 0：457 文件语法、lint、密钥、结构、契约、OpenAPI、权限/环境模板、安全和聚合等价全通过；主测试与 RAG 覆盖率 85.49%，`failed_tests=[]`、`blocking_sections=[]`；客户端编译门通过。非阻断警告为 feature_list 12 条 in-progress 与备份新鲜度未演练；第三方日志仍显示百炼视觉/腾讯 COS未配置、百度 OCR 占位 key 401。
- 百度 OCR 从仓库外 `_local_keys.env` 注入后真实 token 获取和截图识别均成功，截图中的 `output104` 被识别；门禁里的百度 401 已归因为测试进程未注入 Key。`start_all.ps1` 已统一加载本地密钥文件。
- 用户明确 104 云打包由用户执行；开发 C 未启动打包。待 APK 返回后继续 IN-06～IN-08、历史照片 GPS、蜂窝暂缓真实行为、冷启动旧 token、D-18/D-19 后台同步与四项尸检。

## 2026-10-29 · ADB 通道真机测试与两处回归修复

- 按用户要求切到 `ENV=dev + REAL_DEVICE_HOST=localhost`，标准基座 + `adb reverse tcp:8010 tcp:8010` 启动当前 104 源码。日志确认所有请求访问 `127.0.0.1:8010`，时间轴/统计/回响均 200。
- 已通过：主搜索 `adbprobe` 可见并返回空结果、正文 `adbrecord`、备注 `adbremark`、语音编辑框 `.voiceedit`、连续添加照片 `4/9`、离线保存提示“已暂缓上传”、WiFi 恢复自动补传 3 个唯一 held 项并提交 3 个 L1 事件、时间轴更新。
- 发现 GPS 回归：历史照片被写成 `(0,0)` 并生成错误地点。后端 EXIF、后端 meta、客户端选图回填、上传 meta/照片插件四层统一拒绝全零；专项 `65 passed`。修复后同一照片安全落为 `gps=None/place=None`，不发假地点；原始 GPS 恢复仍需 104/新自定义基座。
- 发现首次录音权限弹窗超过 15 秒时旧看门狗先判失败，`PERM_WATCHDOG_MS` 改为 60 秒。授权后重录与 ADB 语音通道成功，页面识别出真实非空文本并显示 `sensevoice` 通道。
- ADB 测试发现搜索本次请求约 8–9 秒，未达到 3 秒 P95 目标；单样本不作 P95 结论，但列入性能复测。
- 照片执行单 IN-08“照片备注”与当前产品模板冲突：源码注释明确照片帧无备注节，未擅自新增功能，等待产品口径。
- 完整证据与测试数据 ID 见 `docs/parallel-dev-收尾/37_ADB通道真机测试记录_20261029.md`。未删除任何用户数据。
- 修复后最终 `review_agent.py --full` 退出码 0：457 文件语法、lint/密钥/结构/契约/OpenAPI/安全/聚合等价、API 冒烟、research、客户端编译全通过；覆盖率 85.50%，`failed_tests=[]`、`blocking_sections=[]`、`blocking_checks=[]`。客户端已恢复为 104 出包态 `ENV=prod / REAL_DEVICE_HOST='' / PROD_BASE_URL=http://192.168.31.143:8010`，API health 正常。

## 2026-11-01 05:10 · 走查续批 31/76 + 检索地板上线（goal round 2）
- **检索修复**：`retrieval_min_dense_score=0.55` + 新增 `retrieval_min_sparse_score=0.01`（sparse 救援阈值，标定：负样本稀疏噪声 0.0001~0.0005 vs 真命中 0.17+）上线 `backend/.env`；`rag/__init__.py` 地板过滤改 `_trace_num` 兼容 + sparse 救援。**「sparse_score 恒 0」经实测排除**（真实链路带 user 过滤正常输出）。
- **测试**：conftest 新增 autouse `_autouse_retrieval_floor_disabled`（先例同 wechat 凭证沙箱）；全量 **1191 passed**。
- **走查（P0 3.3 + 1.4）**：待确认卡「点照片只进详情」✅×2、「确认→卡片落当日分组」✅（设备端 confirm 200 + DB confirmed + 重启后主题卡在时间轴）；**「忽略」按钮无响应 = 新缺陷**（多坐标/连点/长按全无效，同屏确认按钮可点 → 疑命中区偏移或 tap.stop 失效），已登记台账 §4.9。
- **环境**：后端重启加载新地板；RQ worker 重启（原 worker 已死、队列积压已清）；走查账号造 2 条 pending L2 事件用于走查（芦苇剪影 draft 仍在库）。
- **进度**：76 条已验 31；handoff §2.1/§2.4#7 已同步。

## 2026-11-01 06:15 · 3.3 四类操作全绿 + spacer 布局修复（goal round 3）
- **修复**：pending 卡按钮行落入底部 tab 浮层触摸拦截带 → 新增 `.pending-actions-spacer`(220rpx)（`tab-index.css` + `TabIndex.uvue` 各 1 处，编译门 109040ms 通过）。min-width/margin-bottom 两套试错已撤销。
- **复验（全部设备端）**：忽略 ✅（声音碎片卡消失、DB 保持 draft=本地隐藏语义）；确认 ✅（芦苇剪影 confirm 200 + DB confirmed + 落日分组）；语音播放 ✅（按钮变暂停、进度推进、不跳详情）。
- **判定教训**（lessons 新条目×2）：布局拦截类 tap 失效 ≠ 注入不可达；对照实验须含「目标按钮换位置后可点」。
- **进度**：33/76。台账 §4.9 两次修订 + handoff §2.1 已同步。

## 2026-11-01 07:45 · P0 process_content 硬超时 + PG exact 豁免 + 走查 4.3/4.4（goal round 4）
- **P0 修复（handoff §2.4#1）**：`process_content` 应用层硬超时——Windows SimpleWorker 上 RQ job_timeout 不生效（signal.alarm 仅 Unix），实现体拆 `_process_content_impl` + 外层线程池 `future.result(timeout=settings.pipeline_hard_timeout_s=900s)` 守护；超时置 failed+retryable+`PIPELINE_HARD_TIMEOUT` 交 RQ 重投，泄漏线程 daemon 化不阻塞消费循环。新增 `tests/test_pipeline_hard_timeout.py` 3 passed。
- **回归修复（上轮地板引入）**：R-1 地板误杀 PG exact 通道命中（dense/sparse 双 0 是通道属性）——搜「deletemark-1101-test」命中不了同名内容。修：`_is_pg_exact` 豁免。负样本仍 0 条，test_rag 34 passed。
- **测试基建发现（预存）**：test_pipeline.py/test_search.py 全量连跑在基线即 access violation（transformers 模型加载竞态）、test_agg_fixtures_parity 缺 scripts.gen_agg_fixtures 模块——均与本批无关，已用基线 stash 对照证实。
- **走查**：4.4 搜索→详情→删除→重搜 0 条闭环 ✅；4.3 真空态文案 ✅。进度 **35/76**。
- 环境：backend/worker 已重启载入全部修复；逐文件全量测试通过（绕开预存崩溃链）。

## 2026-11-01 08:10 · 走查 40/76（D/E/F/G 域）+ tab 坐标勘误（goal round 5）
- **tab 坐标勘误**：正确热区 y≈2300（图标中心），y=2320 落 tab item 间隙被吞——此前「我的 tab 切不动」多为坐标误差。§4.11 已记录。
- **走查新增 6 条**：5.1 AI 流式完整 ✅、5.2 流式中切 tab 回复不丢 ✅、6.2 已删除内容显式错误态 ✅（P1-19 修复实证）、7.1 我的页统计真值 ✅、8.1 未读数 ✅、8.2 已读红点消失 ✅（标题计数口径待确认）。
- **新登记待查**：详情错误页「返回」按钮 tap 无响应（系统返回键正常）。
- 测试数据：capsule_due 消息 #10711（指向已删除内容，走查用）。
- 进度：**40/76**。

## 2026-11-01 09:10 · F 域走查 + P1 修复 Map.keys()（goal round 6）
- **P1 修复**：画像管理主题数/列表恒 0 —— `applyThemes` 的 `Map.keys().length` 在 UTS(Kotlin) 无该属性 ⇒ 循环零次。改 `Map.forEach`。调试日志（dbg-f72）证实数据到达 5 条 L2 而渲染 0，修复后真机复验主题数 5、列表排序正确。已撤临时日志。
- **走查**：7.2 ✅（修复后）、7.3 ✅（主题详情 3=3 一致）。
- **数据修复**：走查账号 event_items 被多轮实验耗尽，幂等补挂成员关系。
- 进度：**42/76**。

## 2026-11-01 10:12 · G 域回响卡走查 + P1×2 修复（goal round 7）
- **P1 修复×2（TabIndex.uvue）**：① 快照命中路径 echo 永不拉取（refreshSilently 补 fetchTodayEcho）；② 划掉后卡片残留半渲染壳（v-if 对象→null 部分更新，P-4 同族）→ 改恒渲染 + ui-hidden + 镜像 ref + setEchoNull() 统一入口。
- **走查**：8.3 回响卡显示 ✅（造数据：acffe24d taken_at 改 2025-11-01 + 清 echo_history）、3.4/8.4 划掉干净消失 ✅（dismiss 200 + 无残留）、8.5 消息页单源同步 ✅。
- **判据澄清**：「点划掉跳详情」是点击落点误差（整卡区），非缺陷。
- 进度：**45/76**。

## 2026-11-01 10:32 · G/J 域走查 48/76（goal round 8）
- **走查 +3**：8.3 弹层 ✅、8.6 双击重温一层 push ✅、8.8 缺内容显式提示 ✅（同 6.2 链路）。
- **10.1 行为差异**：栈深 3 返回键逐层弹出 vs 判据「一步回壳」——需产品确认预期口径，非崩溃。
- **数据**：我的页统计随真实数据更新（5 回忆/4 照片/1 语音）。
- 进度：**48/76**。

## 2026-11-01 10:40 · G/J/H 域走查 49/76（goal round 8 续）
- **+8.3 弹层** ✅、**+8.6 双击重温一层 push** ✅（返回一步回消息页无残留）、**+8.8 缺内容显式提示** ✅（同 6.2 链路）。
- **10.1 行为差异**：栈深 3 返回键逐层弹出 vs 判据「一步回壳」——待产品确认。
- **9.1 部分验证**：export API 200 + 客户端实现完整（P1-39 真实路径披露）；弹窗在模拟器未出现，待真机复验。
- 进度：**49/76**（严格口径）；handoff/台账 §4.14 同步。

## 2026-11-01 11:15 · 门禁收敛 + 三批 commit（goal round 9）
- **review_agent 快速门全绿**（此前 8 轮积累 4 类阻断）：env_template（4 新配置进双模板）、openapi_snapshot（重导）、structure（3 文件超阈显式登记 filesize.allowlist + 新增 db/alive() 软删过滤唯一出口收敛 dup）、lessons 登记。
- **三批 commit**：af3ce3a（backend 检索+超时+棘轮）、6e806e8（client 三修复）、5c34a21（docs 台账）。
- 存量 108 文件为上一 agent 遗留工作，未纳入本 goal 范围，保持原样。

## 2026-11-01 12:00 · 启动事故修复 + F 域走查 51/76（goal round 11）
- **启动事故**：上一 commit 的 db/alive.py 引用不存在的 app.db.models.base ⇒ backend 拒启动（healthz 503）。修：Base 实际在 app.db.session（586d71b）。lessons：py_compile 不验证 import 目标。
- **走查 +2**：7.5 性格标签锁定文案 ✅（真锁定实现一致）、1.7 画像重建复验 ✅（刷新→更新→按钮态恢复）。
- **7.4** ⏸ 无 AI 标签数据可构造，待补验。
- 进度：**51/76**。

## 2026-11-01 12:20 · 7.4 尝试与收尾（goal round 12）
- **7.4 跳过**：模拟器无中文输入手段（ADB text 不支持中文、相册弹层误触链），详情页定位受阻；代码级已覆盖（locked_tags 测试 12 passed）。移交真机。
- **数据收尾**：回响测试数据 taken_at 已恢复。
- **走查终态：51/76 已验 + 7.4（待真机）+ 9.1（部分验证待真机）+ 6.7（需隔日）+ 4.2/5.3-5.6（需真机断真实网络）+ 7.6/7.7（需访谈场景）+ 9.4（登出有数据风险）+ 10.1/10.5（需产品/工具）= 模拟器可走查项**已全部覆盖**。

## 2026-11-01 13:25 · 9.4 走查 + 10.1 拍板落地（goal round 13）
- **10.1 拍板落地**：逐层弹出=预期（判据改），10.1 勾通过；决策台账已登记。
- **9.4 三层验证** ✅：弹窗 UI 正确 → 服务端 logout 吊销 refresh（401）→ 新设备隔离（0 hits）。模拟器系统弹窗不响应注入（已知限制），本地清空 UI 步骤移交真机。
- **数据保全**：重装 App 后 device-login 恢复峰宝账号，13 条 contents 完好（走查基础未破坏）。
- 进度：**52/76**（+10.1 拍板通过、9.4 服务端层通过）。

## 2026-11-01 13:55 · 断网场景复验 4.2/5.3/5.4（goal round 13 续）
- **方式升级**：停后端进程（比飞行模式真实——客户端到服务端完全不可达）。
- **+3 条**：4.2 失败态正确区分 ✅、5.3 发送失败卡 ✅、5.4 重试被真实回复替换 ✅（重试卡像素中心 (320,750) 才命中——hit-test 中心与视觉中心偏差教训复用）。
- 进度：**55/76**。

## 2026-11-01 14:00 · 检索域回归复验（goal round 14）
- **4.1 竞态防串** ✅（walk→sun 切换，旧响应不覆盖）；**4.3 精确通道** ✅（地板未误杀）。
- 进度：**55/76**（4.1/4.3 复验计入回归通过，不新增计数——此两条例行复验）。

## 2026-11-01 14:35 · 2.9 三段验证 + chip 机制确认（goal round 14 续）
- **2.9** 🟡：代码级+后端级+机制级三段验证通过，toast 目击被输入框焦点问题挡住（模拟器无软键盘输入），移交真机。
- **chip 选中机制** ✅（事实 chip 金色描边）。
- 发现教训：所有「设备交互验证」需先做输入可行性评估（软键盘/中文/焦点），避免无谓的注入尝试轮次。

## 2026-11-01 14:50 · 6.7 票据过期调查（goal round 15）
- **发现**：缩略图/hero URL 按需签发（每次请求新签 24h）⇒「隔天裂图」场景在正常流中难自然出现。
- **6.7** 🟡：@error 回落占位图代码在位（P2 E-5），场景构造移交真机/单测。
- 进度：**55/76**（6.7 判代码级通过，不计数）。
## 2026-11-01 · Agent 服务线 G0/G1 基线加固

- 新建 `codex/agent-baseline-hardening` 分支，起点 `develop@f010d7f`；保留用户已有的
  client manifest/config 与 release 目录改动，不混入本次 Agent 范围。
- Agent 依赖修复：补 HTML 抽取真实需要的 `beautifulsoup4`/`lxml`，锁文件同步；补 Ruff
  开发依赖并建立 Python 3.12 独立规则集。历史 142 项 Ruff 问题已清零，格式检查通过。
- 新增隔离测试库初始化脚本 `agent/scripts/init_test_db.py`：拒绝非 test 库名，只建
  Agent 三表，幂等写入七个分类种子。本地创建 `yishu_agent_test` 后初始化结果为
  `tables=3/3 categories=7`。
- `agent/tests` 当日基线：**194 passed / 1 warning**；警告是 LangGraph 1.x 的
  `AgentStatePydantic` 弃用提示，不影响当前行为。`uv lock --check`、生产依赖导出、
  `compileall` 均通过。
- 新增 CI `agent-gate`：Python 3.12、uv 0.13.6、完整 Ruff、隔离 PostgreSQL、pytest
  和 Dockerfile 真实构建；Dockerfile 同步钉住 uv 版本。
- 启动收口：重写 `agent/README.md`，删除旧的 flow/5000 用法；PowerShell/POSIX 本地
  脚本固定调用 `agent/.venv`。以专用测试库和显式占位模型配置启动成功，`/health`
  返回 `status=ok / db_configured=true / auth_enabled=true / degradation.total=0`。
- 静态检查同时修复真实问题：导出与“本周新增”改 aware UTC、异常链补 `from`、临时目录
  去掉硬编码 `/tmp`、可选文档解析依赖改惰性加载。
- 未完成：真实 Agent 模型 key 缺失，故 T1 未验；本机访问 Docker Hub 拉取
  `python:3.12-slim` 超时，容器构建待 GitHub Actions 实跑；真机三项仍待设备证据。
  详情见 `docs/Agent服务线基线加固_20261101.md`。
- 仓库快速门禁 `scripts/review_agent.py` 退出码 0。
- 用户提供独立 DeepSeek Key 后写入本机忽略的 `agent/.env`（未回显、未入库），
  backend 与 Agent 同步生成随机共享 token。`probe_model.py` 真实调用成功。
- 定位并修复 `scripts/dev/start_all.ps1` 混用 backend 虚拟环境启动 Agent 的缺陷：
  原启动因 `langchain_core` 缺失直接失败；现分别选择 backend 与 `agent/.venv` Python，
  并前置检查各自依赖。修正后全栈健康检查通过。
- T1 真实验收：非流式 HTTP 200 / **5625ms**；流式 5 preview + done / **1483ms**；
  DSML/tool_calls 标记未泄漏；真实工具调用 `get_recent_memories` 完整 started/done /
  **3468ms**，无资料时正确拒编；会话历史回读 user+assistant 共 2 条。

## 2026-11-01 · 冷启动旧 token 上传修复

- 用标准基座可控复现过期 access token 冷启动：页面请求收到 401，单飞 refresh 成功；
  相册上传同时开始，原实现因上传 init 再撞 401 产生 8 张失败。
- 根因不止认证：`formPost` 错用 `ensureLogin`；上传状态查询绕过 `rawRequest`；
  Android 标准基座对 MediaStore 绝对路径要求 `file://` 包装，否则 `uni.uploadFile`
  可能永不回调。multipart 另补 JS 看门狗与非阻塞超时落定。
- 修复后再次只置无效 access token、保留 refresh token 并回退相册游标：19 张照片
  自动上传完成，数据库 `upload_tasks=19 completed / upload_chunks=19 / contents=19`；
  端侧聚合 1 个 L1 事件并成功上云 `accepted=1`，真机失败横幅消失。
- 完整证据见 `docs/parallel-dev-收尾/39_C端冷启动上传修复记录_20261101.md`。
  104 发行包冷启动仍待打包验证；测试照片内容未擅自删除。

## 2026-11-10 · 后端作战手册 v6 阅读、任务梳理与旧文档清理

- 用户指定根目录新版 `忆述光华_后端作战手册_20260924.md`；全文阅读后新增 `docs/后端任务梳理_20261110.md`，按环境核对、备份优先、B-2 安装与验证、B-3 分期验收、B-4 基准、B-5 三评测器及 E/G 资料准备拆解，逐项列交付证据。未改业务代码、未连接服务器、未执行 cron/迁移/真实评测。
- 手册 v6 记录服务器已上线；本轮将 STATE.md 中后端“未开通”阻塞更新为待实机复验，线上空 crontab、零备份、提交与迁移版本均明确标注来自手册。手册正文残留等待服务器、旧 head、失效样本路径等冲突已在梳理稿标明。新版所引 11-10 云服务器现状配套文档本仓库未找到；本机 HEAD 与缓存 origin/develop 都为 233b7f3，本轮未拉取。
- 删除五份未跟踪旧资料：docs 下 v4 后端手册、infra/docs 下两份旧手册，以及 docs/服务器迁移_for_agents_20261026.md、docs/服务器迁移审查_20261026.md。旧审查风险摘要保留为待复验清单，未将删文当作缺陷关闭。根目录新版 SHA256 删除前后一致：709B665AC6FB7769C9DD57F9E4D6D908EA5CE0734F6C03EA2EE6A87B75664194。
- 旧 B2–B5 执行顺序页改为新版指针；决策台账补 §21；feature_list 仅补 B-3 文档证据及维护日期，全部能力状态保持原样。根目录 G 批 CSV、outputs 的模板/100 题试填表、其他用户未跟踪资料及验收证据保留，样本尚未转换校验，不作正式质量结论。
- 已验证：启动 init.ps1 通过；七个本地 Markdown 链接目标存在；feature_list 可解析且所有 id/status 与会话前一致；文档搜索只剩根目录一份后端手册，旧服务器迁移文件已不存在；git diff --check 通过。项目 .venv 的 review_agent.py --full 已启动，结果另追加。
- 继续收尾：上次门禁会话 ID 已不可恢复，manual-v6-full.log 为空，review-report.json/test-report.json 仍为 10-26 旧文件，因此没有本轮全量结果。未用旧报告推断通过或失败用例。
- 临时包装仅给原 review_agent --full 的各检查加分项进度，未修改门禁代码或判据。语法、lint、密钥、结构、跨轴、环境模板、OpenAPI、端口、状态、安全、聚合等价均已返回通过；客户端编译明确为缺 HBuilderX CLI 的 skip/降级。随后进入 run_tests，在诊断 180 秒总时限内未返回；没有本轮失败用例清单或覆盖率，不能宣称全量通过。诊断进程的沙箱内终止尝试未成功，进程清理单独核验。证据：.cowork-temp/manual-v6-gate-trace.log（本地忽略产物）。
- 已通过标准初始化复验、git diff --check、新手册 SHA256 与能力状态一致性检查；本轮按未取得完整全量通过报告处理，未创建提交。门禁诊断与报告新鲜度教训已通过 scripts/lessons.py add 登记；未修改业务代码或门禁实现。
- 本轮专用门禁诊断进程清理完成：按脚本绝对路径精确匹配，匹配数 0；未停止其他 Python 服务。

## 2026-11-10 · 分步完成计划书与 develop 快进同步

- 按用户要求新增 docs/后端分步完成计划书_20261110.md：10 步列明前置条件、动作、交付和验收；保留 B-3 一个发布周期，观察期内顺序推进真值与评测；B-4/B-5 共用护栏评测器。原任务梳理与旧 B2–B5 顺序页均补计划书指针。
- git fetch 实核本地落后 36 个提交（233b7f3→12c44c7），随后 git pull --ff-only origin develop 完成快进；HEAD 与 origin/develop 差距为 0/0。本地六份改动先写补丁、文件副本和清单到 .cowork-temp/plan-sync-20261110，再定向 stash。恢复时 STATE、lessons、台账、progress 四文件冲突已逐块合并，保留双方正文；Git 索引已恢复原有未暂存状态，无未解决冲突。未对业务代码另作改写，未部署生产。
- 完整性核验：拉取前 4170 个未跟踪文件逐个 SHA256 对比，仅本轮主动更新的任务梳理变化；部长原稿哈希不变，用户数据和原有输出保留。计划书不含用户要求排除的操作说明；18 个文档链接目标存在，能力 id/status 全部保持原样，init.ps1 与 git diff --check 通过。
- 新基线的全量门禁已启动，临时包装仅打印原检查分项进度；静态轴已返回通过，最终结果另追加。本地备份和专用 stash 暂保留，未推送。
- 同步后全量结果：语法、lint、密钥、结构、跨轴、环境模板、OpenAPI、端口、状态、安全及聚合等价已返回通过；客户端编译因缺 HBuilderX 明确降级。run_tests 长时间没有返回，两个正式报告仍为 10-26 旧文件。本轮只读查询系统进程的提权请求未获授权，未继续查询；通过原执行会话 Ctrl+C 停止本次门禁，退出码 1。此退出码表示会话停止，不是已定位到测试断言失败。全量仍未完成，未创建提交，也未改低门禁标准。
- 计划书与文档检查、Git 快进与冲突清理、资料哈希对比均已完成。本轮未运行生产命令、未迁移数据库、未启动计划中的功能开发。后续执行从计划步骤 0 开始，实际进度只看 STATE.md。

## 2026-11-10 · 新对话逐项执行交接规则

- 用户要求创建新对话执行后端分步计划，本次只启动步骤 0。每项完成后汇报并停止，由用户明确决定下一项是否开始。
- 涉及代码修改：本地修改/验证 → 推送 GitHub → 跟进同一提交全量门禁（可能超过 15 分钟）→ 展示结果并向用户确认 → 明确获准后部署同一提交。禁止先在服务器上修改代码；部署确认与下一项继续确认独立处理。
- 上述约束已写入计划书与 STATE；本轮只补交接规则，不执行生产变更。现有未提交文档和用户未跟踪资料须由新对话保留。


## 2026-11-10 后端计划步骤 0：基线与环境只读核查

- 本轮只执行计划步骤 0，沿用当前 checkout；未动生产配置/代码、未执行迁移、备份、cron 安装或服务重启，未进入步骤 1。
- 证据：docs/后端步骤0_环境核对单_20261110.md；本地原始记录位于 .cowork-temp/step0-20261110/。本机/远端/生产版本、拓扑、依赖、配置存在性与模型、cron、备份元数据已实核；没有读取敏感话题正文或输出密钥值。
- GitHub 实时 compare 返回与本地 HEAD 相同；生产文件哈希不一致且没有 Git 元数据，不能沿用手册的线上 SHA。备份与 cron 已存在的实测事实已登记，恢复能力仍待验。当前结论、缺项与下一步仅见 STATE.md。
- 初始化通过，JSON 与 diff 格式检查通过。沙箱内门禁因临时目录权限异常退出后，已按具体命令提权运行项目 .venv 的全量门禁，结果另追加；旧报告不作证据。环境上下文教训已由 scripts/lessons.py add 登记。
- 全量最终结果已回填：首次可联网运行1195 passed/16 failed；只在本次进程修正localhost代理绕过后重跑，22:40:32报告为1208 passed/3 failed/4 skipped/22 deselected、覆盖率82.95%，退出1。两项缺HF模型缓存，另有照片向量点为空断言；没有为定位用例名再跑全量。初次与最终报告均单独留档，命令条件及失败用例见核对单。
- 静态轴、API冒烟与聚合验证通过；HBuilderX缺失降级、RAG与真实截图场景的跳过均保留。不宣称完整启动或业务验收完成；门禁未通过，未创建commit/推送/部署。当前仍停步骤0，后续授权边界见STATE.md。
- 收尾初始化与diff检查退出0；22:44:19快速静态门禁退出0，完整报告另存step0证据目录。快速通过不覆盖全量失败，能力状态未改；只读核查结束，等待用户决定后续。


## 2026-11-10 步骤 0 续办：依赖诊断、环境恢复与 PR 核查

- 用户同意补齐本机基线并要求看 PR；继续限定步骤0，未授权合并PR、进入步骤1或生产部署。证据见 docs/后端步骤0_本机修复与PR核查_20261110.md；当前状态/阻塞见 STATE.md。
- 已读原失败报告并单独复现照片向量失败：日志确认后置索引缺HF本地模型，未改业务代码或测试判据。限定localhost/ysg的迁移脚本发现当前已在c1且有locked_tags，于前置校验停止，没有重复备份/迁移。
- 原.venv先保留再尝试兼容3.12初始化；ensurepip沙箱失败且具体安装/下载权限请求未获批准，已完整恢复3.13原环境，python/pip可用；未绕过拒绝下载，未改系统Python。初始化收尾退出0；本轮没有新的全量通过证据。
- GitHub查到两个开放PR，已查头SHA、目标分支、全部#4 patch及历史CI jobs/reviews/threads；#4冲突且未并入当前HEAD，#5 head已在develop但实际base=main，描述规模过时；两者历史Fast/Full CI success。未发布评论、审核或修改PR状态。
- 收尾快速静态门禁退出0；JSON/链接/diff检查通过，15条能力状态与基线一致。具体安装请求未获批准，原环境恢复后保持可继续；无新commit、push或部署。


## 2026-11-10 步骤0：按用户要求保留D盘原环境并补模型

- 用户明确使用D:/biancheng/py现有解释器，不安装新版本；模型/数据/缓存/临时文件只写D盘。项目.venv实核基于该解释器，现有98个依赖版本快照对照一致。
- 通过原仓库元数据固定BGE-M3 revision，普通HF大文件连接未稳定完成后停止本轮进程，转官方ModelScope镜像；主权重2,271,145,830字节，SHA256与原LFS记录一致。模型及HF/Xet等缓存、TEMP/TMP全部放D盘。
- 原Python3.13离线真实dense/sparse编码退出0；原三项失败回归3 passed，17.53s，无业务代码/测试判据改动。完整门禁及补充RAG结果另回填。环境方案和证据见续办核查单，当前状态仍仅见STATE.md。
- 最终全量门禁于23:38:03返回0，审核/测试报告passed=true、阻断与失败清单空；主套件1211 passed/4 skipped/22 deselected，覆盖83.62%；另显式补跑RAG 22 passed，合并覆盖83.92%。HBuilderX降级与外部配置缺项保留，不外推业务全量验收。
- 收尾核对98个依赖版本、15条能力状态均不变，业务源码/测试无改动，模型被Git忽略；初始化与diff/链接/JSON校验通过。仅验收文档与harness记录作为本轮提交范围；原有其他资料保留，生产未动，停在步骤0等待下一步明确确认。


## 2026-11-11 后端计划步骤1：备份与隔离恢复

- 用户要求继续后只执行步骤1；复核既有每日backup/retention、今天的系统调度日志及新增产物，未重复安装或改cron。范围、时点差异与下一步授权见STATE.md。
- 新备份用只读一致性snapshot导出并记录统计；两份SSH独立副本存D盘私有目录，在原有本机PG17全新隔离数据库恢复，通过归档、迁移号、33表结构指纹和逐表行数比对；恢复期间原本机ysg库不变。证据见docs/后端步骤1_备份恢复验收_20261111.md。
- 生产只新增备份和清单、验证后转正式文件并收紧备份目录/文件权限；应用源码/配置/服务/数据库未动。首次stdin校验未通过的.part保留诊断，不计有效备份；生产容器临时复制校验请求未获批准后，未执行该操作，转本机安全恢复路径完成。
- WAL/PITR、自动异机复制、应用成功日志及空业务表带来的验证边界均如实保留；未进入步骤2。初始化通过，收尾全量门禁已准备执行，结果另追加；仅验收文档和harness记录进入本轮提交。
- 收尾全量门禁于10:02:13生成新报告，退出0，审核/测试passed=true，阻断与失败清单均空；1211 passed/4 skipped/22 deselected，覆盖83.62%。API冒烟与聚合验证通过，HBuilderX缺失降级及RAG未重跑均明确保留。原始报告在本步骤D盘证据目录单独归档，未引用昨晚旧报告充数。
- 两份恢复证据与33表统计/结构、迁移号、源及副本哈希、cron前后hash、本机D盘卷和私有目录权限均已核对；98个依赖版本和15条MVP能力状态不变。步骤1数据库备份/恢复及既有每日任务验收已收口，WAL/自动异机复制等边界见STATE.md，停下等用户决定步骤2。

## 2026-11-11 后端步骤2：业务 cron 本机实现与验收准备

- 用户要求继续并明确直接在develop修改；不用新worktree、不安装新Python/依赖，缓存/数据/模型/临时文件只写D盘。启动初始化通过，当前状态与下一步只见STATE.md。
- 生产只读核查四业务cron缺失、实际systemd环境为deploy/.env，六相关基线模块哈希匹配；未改线上代码/配置/cron/数据库或重启服务，37项其他源文件差异保留。
- 负向回归复现每日复盘同日重复消息；补用户/本地日PG事务锁与持久化检查，已归档也去重。新增维护入口先加载env，输出计数与失败类型、部分失败非零退出；cleanup默认预览，正式删除须显式开启。
- 首轮定向29 passed，含重复/并发/跨日复盘、胶囊重复补扫、日志隐私与真实Redis/RQ消费；扩大定向和全量结果随后追加。异常和修复按lessons工具登记；具体方案见docs/后端步骤2_业务定时任务_20261111.md。
- 扩大定向48 passed；GitHub直连失败后按本机已有系统代理单次命令获取新develop，远端仅两处Agent测试差异。两条未推送文档提交重放至新基线，autostash原样恢复，无远端历史改写。合流后全量门禁于11:06:23退出0：1225 passed/4 skipped/22 deselected，覆盖83.67%，失败/阻断清单空；API冒烟和聚合通过。HBuilderX缺失降级、RAG本轮未重复执行均保留，98依赖/15能力状态不变。
- 本轮代码按用户要求直接提交develop，之后推送并跟进同一SHA全量CI。此条为提交前记录，不能当成远端CI或生产部署已完成；实际推送/CI结果由本次会话交付链接核对。生产未部署，授权与跨日验收边界只见STATE.md。

## 2026-11-11 步骤2：用户确认后的维护部署

- 用户明确要求开始部署；复核d4530ea同一SHA的GitHub CI 42950875870已completed/success，三个Gate均通过，含Agent194和RAG22。再核生产六模块/原cron无漂移后，按已确认文件范围部署，不同步整仓。
- 11:26:33北京时间完成三Python文件/范本安装与四cron追加，原备份两条逐字节保留，cleanup仍dry-run；线上release目录保留原文件/crontab及报告。其他源文件哈希不变，162生产依赖/环境/PID均不变，API健康200，无服务重启或schema修改。
- 11:32受控用户真实重投由既有worker完成，重复扫描0；胶囊1→0、复盘生成1→跳过1。限定测试数据及已结束任务清理后逐表计数复原；空文本验证不外推AI质量。
- 11:33四条原cron命令在空环境手动试跑均退出0，独立日志0600；缺失env故障探针退出1。只计人工验证，自然每日周期尚未覆盖；当前观察时点和下一步仅见STATE.md，未进入步骤3。
- 原始部署/验收/日志证据仅留D盘忽略目录及线上受限release目录；本轮仓库变更只有部署记录与harness指针，不改已部署业务代码。

## 2026-11-11 步骤3有条件续办：只读核查与D盘副本演练

- 用户明确要求新对话核实步骤3条件，满足则继续；按计划开始条件执行可恢复备份/可用密钥检查和隔离演练。init.ps1通过，原D盘Python/依赖不变，原有WIP保持原样。
- 生产只读核验两把32字节独立钥匙、运行时/持久配置/worker一致、合成值加解密通过；敏感表0行，未把零缺失扩大为真实存量解密通过。线上画像文件差异经逐字源码比较，ProfileSensitive类与本地一致。
- D盘新副本再次恢复33表73行并核对schema/计数；合成密文dump恢复、错误测试钥匙拒绝、两行迁移降级/重新升级通过，27项现有回归通过，原本机应用库结构/行数不变。生产钥匙未复制本机，生产代码/配置/库/cron/服务未修改。
- 用户说明目前运维负责人是自己、发布周期未约定；独立钥匙保管及取回尚无证据，不能登记正式发布观察起点。建议及待验边界已登记台账§26，完整证据见docs/后端步骤3_加密副本演练与待验项_20261111.md；当前状态、下一步和时点只见STATE.md。
- 步骤2只读观察排除手动试跑，已有两次自然重投成功，未将完整每日周期提前销项。未进入步骤4，也未删除旧topic列。
- 本轮全量门禁14:16:41退出0：review/test均passed=true，失败/阻断清单空；1225 passed / 4 skipped / 22 deselected，覆盖率83.67%，API冒烟/原型验证通过。客户端缺HBuilderX明确降级，RAG本地主套件未重复运行；报告已留档。

## 2026-11-12 步骤2完整每日自然调度与备份恢复验收

- 按用户请求核验已跨24小时的业务cron；排除人工试跑后24次小时重投、22:00复盘、04:10预览清理和08:05胶囊均有系统调度与成功日志对应，未见漏调度、失败或无结果。复盘自然生成1条；生产源码/crontab未漂移，服务PID不变，健康检查200。
- 当天03:10自然新增dump只读复制D盘，110991字节、SHA256一致；在原PG17的D盘全新隔离库实际完整恢复，public业务域33表120行、迁移/结构/逐表计数与生产当前只读snapshot一致；归档共37项TABLE DATA，包含memory域。原本机应用库未变，生产无写入、无重复部署或业务手动触发。
- 证据见docs/后端步骤2_自然调度验收_20261112.md及docs/evidence/backend-step2-cycle-20261112.json；当前验收结论、下一步及范围只见STATE.md。cleanup仍dry-run，正式删除、WAL/PITR、自动异机备份和步骤3独立密钥保管分别保留。
- 初次本机恢复遇容器刚启动的readiness窗口，健康探针ready后继续成功，未重启或修改生产；已登记教训。
- 11:52:49本轮全量门禁实际结束、退出0，审核/测试passed=true，failed_tests/blocking_sections均空；1225 passed / 4 skipped / 22 deselected，覆盖率83.68%，API冒烟/聚合验证通过。缺HBuilderX明确降级，22条RAG未纳入本地主套件，完整报告已私有留档、hash入脱敏证据。

## 2026-11-13 步骤3原生产密钥加密交接与一周口径

- 用户明确要求从服务器找到两把原key交本人保管，周期暂定一星期；只读核验原值与API/worker一致，未替换key或变更生产配置。
- 新增本机保管工具及6项合成key回归；用户完成密码窗口，保存后的加密文件于21:40:52在服务器内存完成原key一致性及AES/HMAC恢复核验。保管包已交付本机链接，不含密码/明文key，不入Git。
- 今日自然备份114813字节在D盘新隔离库完整恢复，public域33表150行、迁移/结构/计数一致，原本机应用库未变；本机服务readiness恢复后继续，没有修改生产。
- 用户一周观察口径登记台账§26补记，具体起止与状态仅见STATE；旧topic列继续保留，不自动进入下一步。详细证据见docs/后端步骤3_密钥交接与一周观察_20261113.md。

- 本轮最终全量门禁退出0，审核/测试passed=true，失败/阻断清单空；=== 1231 passed, 4 skipped, 22 deselected, 58 warnings in 350.20s (0:05:50) ===，覆盖率83.67%，API冒烟/聚合验证通过；缺HBuilderX降级。初轮Docker退出的API超时及修复单独留档，没有修改断言。步骤3第一阶段验收及用户一周观察已登记，具体起止仅见STATE与脱敏证据；不自动进入下一步。

## 2026-11-19 A 线：RRF 参数化 + BM25 离线实验 + SetFit 7 类重训

- `vector_store.search/_rrf_fuse` 增加 `dense_weight/sparse_weight/rrf_k` 参数，默认 `0.7/0.3/60` 与改动前逐字等价；新增 4 个参数化单测，`test_rag.py` **34 passed**。
- 新增 `research/rag_benchmark/bm25_experiment.py` 与 `bm25_experiment_report.json`：truth-50 同口径四组，A/B `hit@3=0.8605`、C `0.8372`、D `0.814`；BM25 top10 新增 18 条相关命中，但三路融合未提升 hit@3，**暂不加入生产主链**（报告含直连 Qdrant 的口径 caveat）。
- 重跑 A 批基线 JSON：`hit@3=0.6667` / 负样本 `1.0` / route `0/1`；8 个失败 query id 已落盘。
- SetFit 7 类模型本地重训完成：70 训练 / 14 评估、**14/14（100%）**、门禁 ≥75% 通过；模型 2.2G 在 `backend/models/setfit-classifier`（gitignored），需随部署包/对象存储交付。

## 2026-11-23 LiteLLM 网关接入：Lingqu 默认模型迁移 + 20 场真实对话

- 接手上一轮网关落地（交接件已随 harness 清理删除，内容见 git 历史），不重做已完成的服务器部署；未修改服务器 .env、未轮换 Key、未重启服务。
- Lingqu 目录迁移到 `2026-11-23.2`：默认 `deepseek/deepseek-v4.1-flash`（上游 `deepseek/deepseek-flash`），修正 context window 为官方 `/models` 返回值 1,048,576；保留 `deepseek-v4-flash` 网关别名仅兼容旧调用方。
- 修复公司网关接线：设置 `COMPANY_LLM_BASE_URL` 时 LiteLLM 使用 `openai/<model>`，直连厂商仍使用 `deepseek/`、`dashscope/` 等目录前缀；新增回归断言。
- DeepSeek V4.1 会先输出隐藏 reasoning：`max_tokens≤128` 可只拿到 reasoning、正文为空。Lingqu 统一加 **256 tokens 下限**，probe 从 64 提到 256；实测 256 有正文。
- 修复 roleplay 的 `degraded=("llm",)` 未真正跳过模型调用：现在短路到 DEGRADED_REPLY，`llm_calls=0`，并补回归。
- 真实验证：本地 `127.0.0.1:4001` LiteLLM 等价网关（真实 DeepSeek Key 在进程环境中，未写仓库）通过 `deepseek-v4.1-flash` 返回真实 `content`；20 场 live 对话 **20/20 pass**，c05/c06 为确定性护栏短路，其余为真实模型调用。五家 probe：DeepSeek ok；Qwen auth_failed（DASHSCOPE 为占位 key）；Kimi/MiniMax/GLM 网关未配置对应模型（model_or_endpoint_error），报告 `partial`。
- 测试/门禁：`agent/tests/agentv3 + tests/contract` **258 passed / 2 skipped**；judge **18/18 mutants killed、11/11 probes ok、verdict=pass**；`review_agent.py --full --skip-tests --skip-client-compile` 退出 0；`init.sh` 通过。全量测试层仍因本机缺 backend 重依赖为环境错误，未伪报通过。
- `agent/vendor/linger` 从忽略改为入库：`LOCK.json` 的 hash 校验测试需要这些上游快照；`agent/.gitignore` 仅保留缓存忽略。
- 提交：`164f891`，47 files / +4220 / -150。未处理（用户/运维动作）：服务器上 DeepSeek 临时 Key 轮换、公网 TLS/白名单、LiteLLM DB 模式（Prisma/预算）、L0 compose 真启动（本机无 Docker）。

## 2026-11-23 服务器 LiteLLM 切 Prisma/DB 模式（虚拟 Key / 预算 / 消费统计）

- 用户拍板启用 Prisma/DB 模式，并明确 DeepSeek 临时 Key 不轮换、继续放在服务器 `.env`；同时询问 L0 compose 是什么。
- SSH 免密本次实际可用（`ssh yishu` → `Yishuguanghua`），未再重复上一会话"无 SSH 凭据"的边界。
- 定位到上一轮卡住的真实原因：`setup.sh LITELLM_ENABLE_DB=1` 把 Prisma CLI 首次 `npm install prisma@5.17.0` 放进 LiteLLM 启动路径，600s 超时后 nodeenv 目录存在但没有 node，Prisma 只按目录存在跳过安装 ⇒ 后续启动永久失败。
- 处置：先在 venv 内单独 `prisma generate` 预热 toolchain（Node v26.13.1 / Prisma 5.17.0），确认 `prisma migrate status` 233 个迁移全部应用；再切 `config.with-db.yaml`、写 `DATABASE_URL` 到 `.env`（600）、重启 `yishu-litellm`；最终 `/health/liveliness` 200。
- 生成虚拟 Key `agent-v3`（`max_budget=20`、`budget_duration=30d`）写入 `/opt/yishu/litellm/agent.key`（600，sha256 前缀 `9c48ff11`），master key 只留 `.env`；`agent.key` 已不再等于管理员 Key。
- 验收：用 `agent.key` 调 `deepseek-v4.1-flash` 返回真实 `content`；`/v1/models` 返回 5 个模型；临时 Key `max_budget=0.000001` 第 1 次 200、第 2 次 422 `budget_exceeded`；`LiteLLM_SpendLogs` 7 行、Key `spend` 累加；`.env`/`agent.key`/`.database_url.saved` 均 600。
- DB 密码已在本轮重新生成并同步 `.env` 与 `.database_url.saved`，未回显；回滚备份 `.env.pre-db-20261123172733`、`config.no-db.backup.yaml`、`config.db-working.yaml`。
- 产物：`deploy/litellm-gateway/litellm_db_enable.sh`（一键启用，预热 Prisma + 写 DB URL + 切配置）、`deploy/litellm-gateway/README.db-mode.md`（操作/验收/回滚）、`docs/agent-v3/litellm-db-mode_20261123.md`（证据）；`deploy/litellm-gateway/README.md` 改为"两种模式"并指向 DB 模式文档。
- 本地/服务器边界：应用层不靠 compose 起（服务器 compose 插件不可用），本地统一用 `deploy/up-app-tier.sh`；服务器仍用既有容器与 systemd 服务。
- 未完成边界：`/ui` 只验证返回 200，未做浏览器登录/预算页人工走查；`LiteLLM_ProxyModelTable` 仍 0 行（模型继续从 YAML 读取）；未配 Redis 共享 cache（单实例）；启动日志有 `'Prisma' object has no attribute '_Prisma__engine'` warning，但 Key/预算/消费/真实调用均实测正常。

## ✅ 速查卡 · 2026-11-29 · 真环境验证收口 + 三处性能返工

真数据库 / 真向量库 / 真模型 / 真二进制跑一遍，挖出 5 个真缺陷｜`afcf58b`（`load_owned_entity` 无条件 UUID 校验 ⇒ messages 主键 BIGINT ⇒ 已读恒 404）｜`a9c8e60`（共情守卫缺适用性闸门 ⇒ 任务型回复被判缺共情；`Dockerfile.preview` 缺无头渲染 ⇒ 生产预览永远转不出来）｜`21fa4c8`（RQ worker 每条任务 fork 且重载模型）｜`6eecf88`（dense/sparse 各跑一遍前向 + VAD 三阈值打架）｜数字：单条入库 990→292ms、120 条 118.4→36.6s、长录音 5.2×→27.7× 实时｜验收：保险箱 18 步真 HTTP 全通、ASR 热态 0.18~0.20s/5s

## ✅ 速查卡 · 2026-11-30 · 本地栈重建 + 记忆域行为验证收口

**栈**：`yishu-backend:new` / `yishu-agent:new` 运行中，旧镜像已删（27.2GB→13.8GB）｜`deploy/up-app-tier.sh` 一键起 embedding→backend→agent→worker（顺序、内存上限、`--restart` 全固化）｜网关换官方 `litellm-database` + DB 模式，虚拟 key 可签发/计费（`deploy/litellm-gateway/start-db.sh`）
**修**：后端 OOM（`Exited 137`，根因是后端自加载 BGE-M3 而 Colima 仅 5.77GiB）｜`AGENT_BACKEND_BASE_URL` 未配导致全部工具 `network` 失败｜守卫误判（「妈住院了——…」被判没点名）｜质量校验失败整轮重跑（`save_memory` 被重放，21s）｜网关启动拉价格表（首请求 11~16s）｜DeepSeek `reasoning_content` 400（`split_messages` 未回传，已根治）｜404 业务错误被说成"功能没上线"
**验**：15 轮真实入口对话 **14/15 通过、触达 13 个业务工具**（`scripts/e2e/run_15_turns.py`）｜11 种文件样本上传 **10 通过**（json `CONTENT_006`）｜16 工具逐个真调（`agent/scripts/verify_tools.py`）
**标准**：应用层不再重试（整轮重跑会重放副作用），只留网关 `num_retries: 2`；质量类改「局部改写 + 独立预算」
**已知缺口**：上传文件正文对 agent 不可见（`find_file` 只给元数据）｜`update_memory_summary`/`link_memory_to_collection`/`get_knowledge_summary` 对话里触发不到

---

## 2026-12-01 行为验证（20 轮 / 18 工具 / 7 技能）

**验**：`scripts/e2e/run_15_turns.py`（已扩到 20 轮）→ **20/20 通过，18/18 工具、7/7 技能全部被触发**；`agent/scripts/verify_tools.py` 18 个工具逐个真调，无异常。

**修**：① 技能目录此前只渲染「名称+用途」，从没提 `read_skill` —— 渐进披露缺了下半截，实测 18 轮 0 次技能读取；② `search_favorites`/`list_recent_events` 把"空结果"记成 `success=false`，模型会当成服务坏了；③ recall-events 缺"空结果就停"规则，实测一轮连调 6 个工具撞递归上限、整轮回复作废。

## 2026-12-18 · Prompt P-01 和 P-10 复验

- 八块拼装与原文逐字一致，DeepSeek 24 次请求均成功，6 条收尾场景仍以问题结束。
- 称谓块按完整行控制在 150 字内，后端通过 PersonPort 取数。40 条合成回复无错称，37 条使用首选称呼。抽样范围和逐条记录见 [任务书](docs/任务书/02-Prompt工程任务书.md)。
- 修正快速审核未读到 Git 暂存区的问题。Linux Agent 测试 577 项通过、3 项跳过。文档解析、分层、人物接口、契约和审核脚本复测 118 项通过、1 项跳过。
- 本次没有验证 App 记忆落库和跨轮称谓保持。HBuilderX 注册的是另一工作区，未编译本分支客户端。

## 2026-12-19 · App 对话收尾与记忆保存

- 24 条中文回放通过，6 条日常收尾均为陈述句。按本轮工具回执处理成功、重复、拒绝和结果未知，改写只处理文字。
- 修复首次初始化检查点时的读事务等待和镜像重复写入路径。修复 Android 将成功的 SSE 当 JSON 解析以及文字详情误标为照片的问题。
- 使用独立 Android 调试工程，指向本机测试环境，使用本地同版本依赖并关闭自动相册监听。三条合成消息的记忆与 App 正文一致，重启后可从聊天历史打开文字详情。另经接口验证写入失败、恢复、去重和跨会话回读。见 [验证记录](research/p02_full/2026-12-19-app-chat.json)。

## 2026-12-21 · Prompt 审查整改

- 在 PR #9 的 689f4b1 上修复 A/B 分组与系统提示传递。通过 LangChain 和 Pydantic 分离正文与提问。保留工具回执、后端消息证据和危机短路。
- 已通过 Linux Agent 回归、Promptfoo 两种模式、Gitleaks 暂存扫描和本地 HTTPX 模拟传输测试。云端开通、远端规则及长期记忆和客户端迁移均未执行。
- [实现位置、验证与余项](docs/汇报/Prompt工程审查整改对照_20261221.md)。

## 2026-12-21 · Prompt 审查整改第二轮

- 以 PyBreaker 替换工具熔断状态机。Tenacity 按剩余时间停止重试，写工具不自动重放。
- Promptfoo 增加真实系统提示和内部标识隔离检查，CI 覆盖两种回复模式。LangSmith 改为验证 SDK 实际请求的离线测试。
- [第二轮代码位置、验证与限制](docs/汇报/Prompt工程审查整改第二轮_20261221.md)。

## 2026-12-22 · Prompt 在线模型补验

- 在线测试复用供应商专用凭证配置，增加 DeepSeek 路由断言。原先跳过的两个用例均已单独运行通过。
- [凭证来源、实测结果和验证范围](docs/汇报/Prompt工程审查整改第二轮_20261221.md)。
