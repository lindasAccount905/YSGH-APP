"""忆述光华 backend · 应用配置（pydantic-settings）"""
import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env 固定位于 backend/ 下（无论从仓库根还是 backend/ 启动都能加载）
_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """统一配置中心，读取 backend/.env（参考 .env.example）"""

    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 环境
    app_env: str = "development"
    debug: bool = True
    # CORS 白名单（逗号分隔；审查修复 P1-05：生产默认空=同源，开发放开）
    cors_origins: str = ""

    # 服务
    host: str = "0.0.0.0"
    port: int = 8000
    base_url: str = "http://localhost:8000"

    # 数据库
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/yishu"

    # Redis / RQ
    redis_url: str = "redis://localhost:6379/0"

    # Qdrant 向量库（B2；修复：原代码硬编码 localhost，部署/CI 不可切换）
    qdrant_url: str = "http://localhost:6333"

    # 检索相关性门槛（2026-10-31 · 走查缺陷修复）
    # 0 = 关闭；默认 0.55 = `dense_score`（0~1）必须达到该值才返回，
    # 除非命中关键词（sparse_score>0 直接保留）。
    # 背景：本地无 rerank 模型时原来没有任何分数过滤，搜不存在的词也返回 top-10。

    # 共享 embedding 服务（2026-10-31 · 压测结论驱动）
    # 空 = 进程内加载 BGE-M3（每个 worker 各一份，~1.2GB）；配置后 = 只发 HTTP，
    # 本进程不加载模型。压测实测：4 个 worker 各带一份模型会因页面文件不足
    # (`os error 1455`) 反而降到 0.11 条/秒，配了本项才能线性扩展。
    embedding_service_url: str = ""

    # 共享服务不可用时**是否回退到本地模型**（默认 False = 宁可报错）。
    # 2026-10-31 决策（用户）：回退会把 ~1.2GB 模型加载进当前进程，
    # 一旦发生就会挤爆内存、连带其它服务一起挂 —— 宁可这个 job 失败并重试，
    # 也不能让一台机器因为"想更可用"而整体不可用。
    # 仅本机开发想省事时显式设 EMBEDDING_FALLBACK_LOCAL=true。
    embedding_fallback_local: bool = False

    # JWT（决策 #8；密钥 ≥32 字节，否则 pyjwt 告警）
    jwt_secret: str = "change-me-32-bytes-min-secret-0000"
    jwt_access_ttl_minutes: int = 120
    jwt_refresh_ttl_days: int = 30
    jwt_algorithm: str = "HS256"

    # G1/R6#8（认证安全）：refresh_token 哈希用独立 HMAC 密钥（与 jwt_secret 隔离）。
    # 即使 JWT 签名密钥泄漏，也无法用其伪造 devices 表 refresh_token 哈希；
    # 生产默认值强制替换（见 _apply_production_safety）。
    refresh_token_hmac_key: str = "change-me-refresh-hmac-key-0000000000"

    # B-3: independent, base64-encoded 32-byte keys. No fallback to JWT or
    # refresh keys; rotation requires re-encrypting/re-indexing stored topics.
    profile_field_encryption_key: str = ""
    profile_field_hmac_key: str = ""

    # 外部 API Key
    dashscope_api_key: str = ""
    # 百炼业务空间 ID（sk-ws- 工作空间级 key 必须带 X-DashScope-WorkSpace，SDK 无环境变量兜底）
    dashscope_workspace_id: str = ""
    # workspace 专属 Host 的地域；完整地址仍可用 DASHSCOPE_BASE_URL 覆盖。
    dashscope_region: str = Field("cn-beijing", pattern=r"^[a-z0-9-]+$")
    dashscope_base_url: str = ""

    # ── LLM 供应商选择（2026-10-15 · 台账 §7.27）──────────────────────────────
    # 背景：当日实测机器上一把过期的 `DASHSCOPE_API_KEY`（用户级环境变量）**顶掉了**
    # backend/.env 里有效的 key，而内容护栏是 fail-closed ⇒ **所有内容保存失败**
    # （用户看到"内容含敏感信息未保存"）。故文本类调用不再绑定单一供应商。
    #
    # 文本类调用（内容护栏 / 查询改写 / 意图路由）走哪个供应商：
    #   dashscope（默认，qwen-flash，经 dashscope SDK）｜deepseek（OpenAI 兼容端点）。
    # ⚠️ **视觉调用（照片 caption）恒走 dashscope**——DeepSeek 无视觉模型，
    # 见 `external/dashscope.image_caption` 的注释。
    llm_provider: str = Field("dashscope", pattern=r"^(dashscope|deepseek)$")
    # DeepSeek（OpenAI 兼容）：别名同时收标准名与本机历史变量名 `deepseek-ugsimulator`
    # （2026-10-15：用户机上就是这个名字；用别名收编，免去改机器环境）。
    deepseek_api_key: str = Field(
        "", validation_alias=AliasChoices("DEEPSEEK_API_KEY", "deepseek-ugsimulator")
    )
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"
    # Optional JSON classification via the configured OpenAI-compatible endpoint.
    response_brief_model: str = ""

    # ── 微信绑定（2026-10-15 · 台账 §7.29）────────────────────────────────────
    # 授权登录（uni.login → code2session）成功后写入 `user_wechat_bindings` 用的**渠道**值：
    #   · wechat_app  —— 微信开放平台「移动应用」授权（决策 #8 的"APP 微信登录"）
    #   · miniprogram —— 小程序 wx.login（`/sns/jscode2session` 就是小程序端点）
    # ⚠️ 必须与 `db/models/wechat.WECHAT_BINDING_CHANNELS` 白名单一致（bind() 会校验）。
    wechat_login_channel: str = Field("wechat_app", pattern=r"^(wechat_app|miniprogram)$")
    # 企微「微信客服」Secret —— 用于 `cgi-bin/kf/customer/batchget` 把**客服侧 openid 解析成
    # unionid**（绑定的另一半：App 侧授权拿 unionid ⇄ 企微侧解析拿 unionid ⇄ 同一 user）。
    # 未配置 ⇒ 该解析**安全降级为不解析**（回调仍 200、消息仍记录，只是不归属）。
    wechat_kf_secret: str = ""

    # ── Agent 服务（AG5 接线；独立进程，见 agent/UPSTREAM.md）──
    # 本后端**反代**调用：客户端只认本后端（JWT 鉴权），user_id 只由本后端注入
    # （agent 服务自身不鉴权用户身份 —— 见 UPSTREAM 五-1，故绝不可暴露公网）。
    agent_service_base_url: str = "http://127.0.0.1:8300"
    # 与 agent 服务的共享密钥（对应其 AGENT_SERVICE_TOKEN）；留空则不带该头。
    # ⚠️ 这是 **backend→agent 出站**方向；入站校验请用 agent_service_token_inbound。
    agent_service_token: str = ""
    # agent→backend **入站**专用密钥（X-Agent-Token 校验）。审计修复（2026-11-27）：
    # deps.agent_service_user 原来直接复用出站密钥，与本文件 care_scheduler_token 的
    # "刻意不复用"纪律自相矛盾——出站密钥泄漏会同时打开入站代用户操作的大门。
    # 留空时回退 agent_service_token 保持向后兼容（旧 token + 旧调用方仍工作），
    # 但启动日志会 WARN 提示尽快拆分（见模块末尾 resolve_agent_inbound_token）。
    agent_service_token_inbound: str = ""
    # 第 6 项：cron → backend 的**独立**内部密钥（X-CareScheduler-Token，仅定时进程持有）。
    # 刻意不复用 agent_service_token：那是 backend→agent 的出站方向，共用会让任一方向的
    # 泄漏同时打开两扇门。留空 = 通道关闭，get_carescheduler_user 一律 403（fail-closed）。
    care_scheduler_token: str = ""

    # ── 本地自然日口径（功能修复波 D04-1 · 2026-09-25）──
    # 云侧"本地日"的**单一来源**（见 app/core/timeutil.py）：L1 日聚合与"去年今日"回响都用它。
    # **不读容器 TZ**（deploy 未设 TZ ⇒ 容器为 UTC；若沿用"服务器本地"则等于没修 D04-1）。
    # 值＝IANA 名；MVP 面向单城（沪）故默认 Asia/Shanghai；跨时区用户需 per-user 偏移（待拍板）。
    app_local_tz: str = "Asia/Shanghai"
    # 单轮对话超时（秒）：Agent 含多轮工具调用 + 推理，实测 76s 量级，故默认给足
    agent_service_timeout_s: float = 180.0
    # auto=主通道已有情绪则跳过本地；always=强制本地覆盖；off=关闭本地增强。
    asr_local_emotion_mode: Literal["auto", "always", "off"] = "auto"
    # 生产必须指向部署阶段预置的 SenseVoice 目录，避免首个请求联网下载。
    sensevoice_model_dir: str = ""
    # 腾讯云子账号密钥：别名读取（2026-08-19 对齐 Infisical 命名）——
    # 优先 TENCENT_SECRET_ID/TENCENT_SECRET_KEY（backend/.env 现状），
    # 回退 TENCENT_CI_SECRET_ID/TENCENT_GUANHAIFENG_CI_SECRET_KEY（Infisical 存量名）。
    tencent_secret_id: str = Field(
        "", validation_alias=AliasChoices("TENCENT_SECRET_ID", "TENCENT_CI_SECRET_ID")
    )
    tencent_secret_key: str = Field(
        "", validation_alias=AliasChoices("TENCENT_SECRET_KEY", "TENCENT_GUANHAIFENG_CI_SECRET_KEY")
    )
    cos_bucket: str = Field("", validation_alias=AliasChoices("COS_BUCKET", "TENCENT_COS_BUCKET"))
    cos_region: str = Field("", validation_alias=AliasChoices("COS_REGION", "TENCENT_COS_REGION"))
    # 腾讯云业务标识（非敏感，公开参数）
    tencent_appid: str = ""
    tencent_sts_role_arn: str = ""
    # 对象存储后端（S5-03）：fake=内存（默认/测试）/ fs=本地文件系统（跨进程共享，
    # 根目录 FS_STORAGE_ROOT）/ minio=本地模拟 / cos=生产（腾讯云 COS）
    storage_backend: Literal["fake", "fs", "minio", "cos"] = "fake"
    # 本地文件系统后端根目录（相对 backend/ 解析；2026-08-25 新增，跨进程共享）
    fs_storage_root: str = "data/storage"
    # 媒体下发票据（Valet Key · 2026-08-31 新增）
    # 背景：<image :src> 带不了 Authorization header，私有图片无法用 Bearer 下发。
    # 解法：storage.get_download_url() 签发短时效签名 URL——COS 用原生 presigned，
    # fs/minio/fake 用 HMAC 票据指向 /api/v1/media/{key}（见 services/external/media_url.py）。
    # 签名密钥独立于 jwt_secret（泄漏面隔离）；留空时回退 jwt_secret。
    media_url_secret: str = ""
    # 双 TTL（对齐业界成熟做法）：缩略图长时效配合客户端缓存秒开；原图短时效防泄露。
    media_thumb_ttl: int = 86400        # 缩略图 24h
    media_original_ttl: int = 900       # 原图 15m

    # ── D1 预览派生层（承诺稿 §314 · 2026-11-28）──────────────────────────────
    # 总开关：False = 完全不派生，卡片按原生/仅下载口径出票。
    preview_enabled: bool = True
    # LibreOffice 可执行文件绝对路径；留空 = 自动探测 PATH / 常见安装位置。
    # 配置错（不存在或不可执行）时**不静默回退系统 soffice**，直接降级仅下载。
    preview_soffice_path: str = ""
    # 外部转换超时（秒）：LibreOffice 每次 convert-to、ffmpeg 抽首帧各一次。
    # 不取 RQ 默认 300s：预览是低优附加层，超时应尽快降级，不拖住 worker。
    preview_convert_timeout_s: int = 120
    preview_ffmpeg_timeout_s: int = 60
    preview_job_timeout_s: int = 180    # RQ preview 队列 job_timeout
    # 派生产物保留目标（秒）：当前实现以对象存在性为缓存命中判据，
    # TTL 供运维生命周期策略/后续元数据校验使用，不是对象自动过期开关。
    preview_cache_ttl_s: int = 604800
    # 缓存键 `previews/<sha16>/<kind>` 已纳入 storage_keys.SERVER_NAMESPACES，
    # 票据归属由 media_url.key_belongs_to_user 的 previews/ 显式分支放行
    # （内容寻址键不含 uid 段，真正归属由票据 HMAC 绑定的 uid 保证）。

    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "yishu-photos"
    baidu_api_key: str = Field(
        "", validation_alias=AliasChoices("BAIDU_API_KEY", "BAIDU_OCR_API_KEY")
    )
    baidu_secret_key: str = Field(
        "", validation_alias=AliasChoices("BAIDU_SECRET_KEY", "BAIDU_OCR_SECRET_KEY")
    )
    # 高德逆地理（外部API清单 #5）：别名读取——优先 AMAP_API_KEY（.env 惯例），
    # 回退 AMAP_WEB_API_KEY（Infisical 存量名，2026-08-25 已存）
    amap_api_key: str = Field(
        "", validation_alias=AliasChoices("AMAP_API_KEY", "AMAP_WEB_API_KEY")
    )

    # 可观测
    sentry_dsn: str = ""

    # 企业微信客服回调（F6；未配置时回调验签必拒，配置后启用）
    #
    # D09-8（2026-09-25 功能修复波）：三项均补 `WECOM_*` 别名——`docs/拿key后推进计划.md`
    #   推荐注入的是 WECOM_CORP_ID/WECOM_TOKEN/WECOM_ENCODING_AES_KEY，而本文件原先只认
    #   WECHAT_*，且 SettingsConfigDict(extra="ignore") 会**静默丢弃**别名变量 ⇒ 按文档
    #   注入时 `_wechat_configured()` 恒 False、全部回调 503 且无任何告警。
    wechat_corp_id: str = Field(
        "", validation_alias=AliasChoices("WECHAT_CORP_ID", "WECOM_CORP_ID")
    )
    wechat_token: str = Field("", validation_alias=AliasChoices("WECHAT_TOKEN", "WECOM_TOKEN"))
    wechat_encoding_aes_key: str = Field(
        "", validation_alias=AliasChoices("WECHAT_ENCODING_AES_KEY", "WECOM_ENCODING_AES_KEY")
    )
    # D09-4（同日修复）：企微「回调 Token」（自定随机串）与「应用 Secret」（企微生成，
    #   用于 gettoken）**不是同一个值**。原实现把 `wechat_token` 直接当 corpsecret 用
    #   ⇒ 生产必然 40001 ⇒ 媒体链永久降级。这里独立成项；留空时仍回退 token
    #   （兼容既有单值部署，回退时打 WARNING 指明后果）。
    wechat_corp_secret: str = Field(
        "",
        validation_alias=AliasChoices(
            "WECHAT_CORP_SECRET", "WECOM_CORP_SECRET", "WECHAT_APP_SECRET"
        ),
    )
    # 微信开放平台 code2session 登录（决策 #8；Wave4-L 接入，替换 mock unionid）——
    # 未配置时 dev/test 走 mock、production 保持 501（不静默降级 mock 登录）。
    wechat_appid: str = ""
    wechat_secret: str = ""

    # 内测期设备码登录通道（2026-09-21 峰宝拍板：20 人内测零 UI 改动，按设备自助建档）。
    # ⚠️ fail-closed：**默认 False**——开启后 /api/v1/auth/device 是一条「任意 device_id
    #    自助注册」的入口，若默认放开等于永久留后门；关闭时返回 501 AUTH_014，
    #    语义与「微信未配置 → 501 AUTH_011」「短信未接入 → 501 AUTH_010」完全对齐。
    # 生命周期：内测期置 true → **上架前必须置回 false 并回收**（STATE.md §1.13）。
    allow_device_login: bool = False

    # 用户内容安全审核（B5b #8 · Wave4-L）：适配器开关
    #   tencent_ci = 当前顶替（文本=规则预检+护栏 / 图片=CI image_audit）
    #   aliyun     = 上架前启用（阿里云内容安全增强版，需 AccessKey + 开通「内容安全」服务）
    #   off        = 不调外部审核（文本仅本地规则、图片默认放行；调用方自行决定）
    content_safety_provider: Literal["tencent_ci", "aliyun", "off"] = "tencent_ci"
    # 生成态输出护栏（D10-8 · 2026-09-25 用户拍板「按建议来」）：
    # 四条用户可见生成链（照片 AI 描述 / 事件标题 / 画像开放值 / 对话回复）的审核档位——
    # 规则层（本地词表，零成本）**全量**生效；LLM 级只用于两处：
    #   ① 对话回复：每次一问一答 1 次（直接对用户可见，量小）；
    #   ② 照片描述：**按本比例确定性抽样**（哈希稳定，同一照片不会"这次审下次不审"）。
    # 0 = 照片描述不走 LLM（只规则层）；1 = 全量走（100 用户 × 30 张/天 ≈ 3000 次/天）。
    generated_guard_sample_rate: float = 0.1
    # 阿里云内容安全（Green）AccessKey——⚠️ 不是百炼 DashScope key，需阿里云账号
    # AccessKey + 开通「内容安全」服务（2026-08-26 监控确认：百炼 key ≠ 内容安全 key）。
    # 别名读取兼容 Infisical 存量名。
    aliyun_access_key_id: str = Field(
        "", validation_alias=AliasChoices("ALIYUN_ACCESS_KEY_ID", "ALIYUN_AK_ID")
    )
    aliyun_access_key_secret: str = Field(
        "", validation_alias=AliasChoices("ALIYUN_ACCESS_KEY_SECRET", "ALIYUN_AK_SECRET")
    )
    aliyun_content_safety_region: str = "cn-beijing"

    # Mock 开关：true 时外部 AI 全部走本地 mock（零费用，契约消费方联调用）。
    # 2026-08-26（P1-A 配置对齐）：生产安全默认改 false（fail-closed——漏配环境变量的
    # 新部署若沿用默认 true，短信验证码 mock 直返会造成任意手机号账户接管）。
    # dev/CI 联调可显式 MOCK_EXTERNAL_AI=true 覆盖；测试套件由 conftest autouse 强制 true。
    mock_external_ai: bool = False

    # 双层 Rerank 第一层：bge-reranker 本地模型路径（WP-F；目录不存在则跳过重排）
    # 审查修复(P1-10)：存纯文件名（相对 backend/models），加载侧用 __file__ 解析绝对路径，
    # 消除对 CWD 的依赖（原 "backend/models/..." 仅当 CWD=仓库根才有效）。
    reranker_model: str = "bge-reranker-v2-m3"  # 2026-08-20: 设计指定版（base 留档可回退）
    # 重排低相关过滤阈值（0=不过滤；bge-reranker sigmoid 分数，实测定标）
    rerank_min_score: float = 0.0
    # 2026-08-25 RAG 审查：rerank 默认关闭。实测 CPU 上 bge-reranker-v2-m3
    # 单对 ~850ms——50 候选一次搜索 ~40s，远超 P95<3s 门禁；且 rerank 只重排
    # 候选集内文档，救不了未进 top-50 的相关文档（描述性查询失效根因在召回层）。
    # GPU 部署 / 延迟预算允许时置 true 启用（候选数受 rerank_max_candidates 限制）。
    rerank_enabled: bool = False
    # Wave2-F（2026-08-26）：第一层 reranker 自动启用策略。
    # rerank_auto_enable=True 时运行时自检：torch.cuda（GPU）可用 且 reranker 模型
    # 就绪 → 等效 rerank_enabled=True；CPU / 模型缺失 → 保持关闭（实测 CPU 单对
    # ~850ms × 20 候选 ≈ 17s 超 P95<3s 门禁）。rerank_enabled 显式置 true 时忽略
    # 此开关（显式优先）。
    # 门禁文档化：启用前提 = 部署机 P95<3s 探针通过（GPU 推理 + 候选数受限时可满足）；
    # 未过探针的机器必须保持关闭，以防搜索延迟突破 M1 门禁。
    rerank_auto_enable: bool = False
    # 重排候选上限（防 CPU 延迟爆表；默认 20 → ~17s，仍超门禁，仅建议 GPU 用）
    rerank_max_candidates: int = 20

    # R-1 拒答地板（2026-10-09）：召回层稠密相似度低于此地板的命中整条剔除；
    # 若全部低于地板 → 搜索返回空结果（「答不出来就不答」）。
    #
    # 为什么需要：此前管线里**没有任何拒答路径** —— rerank_min_score=0.0 且 rerank
    # 默认关闭，LLM 精排又明确「绝不增删候选」，所以只要不触发 filter，非空查询必然
    # 返回 top-k，负样本 100% 误召回（门禁 negative_error_rate ≤0.05，实测 0.5714）。
    # 注意这是【召回层】地板，与 rerank_min_score（bge-reranker 重排层）不是一件事。
    #
    # ⚠️ 默认 0.0 = 关闭，即保持改动前的行为。`0.0` 与「地板为 0」等价：
    # 稠密分恒 ≥0，所以 0.0 不会剔除任何结果。
    # ⚠️ 标定现状：2026-10-09 用 50 条真值 + 12 条负样本实测 —— 在当前 117 条
    # **合成语料**上正负样本的 top1 稠密分几乎完全重叠（负 0.4888~0.6907，
    # 正 0.4399~1.0000），**任何阈值都无法在误召回 ≤0.05 的同时保住 hit_rate@3**。
    # 换成词汇覆盖、头部区分度等信号同样不可分（语料含大量占位文本）。
    # ⇒ 本项要真正达标，前置是 §2.1#3「扩真实语料」，不是再调代码。
    #   标定工具与完整权衡表：<仓库>/research/rag_benchmark/r1_calibrate.py
    retrieval_min_dense_score: float = 0.0

    # 稀疏救援阈值（2026-11-01 走查标定）：sparse_score ≥ 该值才视为「真稀疏命中」。
    # BGE-M3 稀疏塔对任意 query 都产出非零权重（噪声 0.0001~0.0005 vs 真命中 0.17+），
    # 所以救援判据不能是 >0；默认 0.01 与噪声带差 20 倍以上，标定数据见台账 4.8。
    retrieval_min_sparse_score: float = 0.01

    # process_content 应用层硬超时（2026-11-01 · 走查 P0）。RQ 的 job_timeout 在
    # Windows SimpleWorker 上不生效（signal.alarm 仅 Unix），单个卡死 job 会永久
    # 堵死单线程 worker。此超时在任务函数内用线程池 future.result() 兜底：
    # 到点置 failed+retryable 交 RQ 重投，泄漏线程 daemon 化不阻塞消费循环。
    # 默认 900s：比 RQ job_timeout(600s) 宽，覆盖 ASR 类长任务 + 重试内退避；
    # 配 0 关闭（不推荐）。
    pipeline_hard_timeout_s: int = 900

    # answerability 拒答（2026-10-23，按《RAG 检索链路与准确率提升方案_20261018》
    # §三 P0-2 / §四 阶段 2-2）：LLM 精排本来就在逐条判「能否回答」（`llm_ops/rerank.py`
    # 的 ans 字段），但此前只用来排序、且约定「绝不增删候选」⇒ 候选全部不可回答时仍会
    # 返回 top-k，系统永远说不出「我没有这条记忆」（负样本误召回 0.5714，门禁 ≤0.05）。
    # 开启后：精排**明确判定过**的候选**全部** ans=false → 整个结果集返回空；
    # 只要有一条判「能回答」就不拒答（不做逐条剔除，避免误伤 hit_rate@3）。
    #
    # ⚠️ 默认 false = 保持现有行为。开启前提（两条都要满足）：
    #   ① 真实 LLM —— mock / 无 key 时精排不产生判定，本闸门自动失效，不会误清空结果；
    #   ② 真实负样本 ≥50 条用于验收 —— R-1 已证明合成语料上正负样本分数不可分，
    #      合成集测出的 negative_error_rate 不能当验收依据（见 r1_calibrate.py）。
    answerability_reject_enabled: bool = False

    # R-4 图片塔适配层（2026-10-14）：`image_vec`（以图搜图命名向量）用哪种模型出向量。
    #   bge_caption      = 现状：图片 → Qwen3-VL caption → BGE-M3 文本塔编码
    #                      （B2-4 允许的**替代路径**，等于用文本塔冒充图片塔）
    #   dashscope_vision = 设计指定方案：图片 → tongyi-embedding-vision-plus 直接出向量
    # ⚠️ 两者是**互不相通的向量空间**，余弦分不可比 —— 切换时必须先用
    #    `scripts/rebuild_image_index.py` 把已有图片点重灌，**再**改这里；
    #    检索端按 payload `image_space` 隔离（旧点无该键时按缺失兼容，不丢）。
    # ⚠️ `dashscope_vision` 依赖百炼「多模态向量」开通（当前未开通），
    #    未开通时该分支会抛错、由调用方降级（照片仍可被 text_vec 搜到）。
    image_tower_backend: Literal["bge_caption", "dashscope_vision"] = "bge_caption"
    # 视觉嵌入维度 —— **必须等于 vector_store.VECTOR_SIZE（1024）**，否则写入 Qdrant
    # 报维度不符。官方支持 64~1152（默认 1152），这里显式取 1024 以复用既有槽位。
    # 依据：https://help.aliyun.com/zh/model-studio/multimodal-embedding-api-reference
    image_tower_dimension: int = 1024

    # 第二层 LLM 精排（Wave2-F 2026-08-26，B2-1 Ilya 方案）：
    # 总开关默认开，运行时再按 llm_available（无 key / mock → 原序返回）自门控。
    # 管线：bge 粗排 top-50→top-10（rerank_llm_candidates）→ qwen-flash 判"能否
    # 回答" → top-5（rerank_llm_top_k）。
    # 门禁文档化：LLM 精排 = 一次 qwen-flash 往返（10 候选一个 batch，实测 ~1-2s），
    # 延迟预算紧张时置 false；真实 key 联调期建议先人工验证 P95<3s 再默认开。
    rerank_llm_enabled: bool = True
    rerank_llm_candidates: int = 10
    rerank_llm_top_k: int = 5
    # P1-A 类目路由（2026-08-25）：描述性查询按规则词表分类 → content_class 过滤，
    # 把干扰类挡在召回路外（修复 descriptive 层 hit_rate@3=0.5 的召回缺口）。
    # 规则词表确定性/零延迟；无主导类别不过滤；空结果自动回退全量。
    class_routing_enabled: bool = True
    # P0-A LLM 改写/路由总开关（2026-08-25 调研后默认开）：
    # 改法三件套——①prompt v2 有门控（短关键词原样返回，只改错字/口语/描述性）；
    # ②双路召回原查询路用生效过滤器（eff_filters，此前误用回退前 filters 恒空）；
    # ③类目路由跑原始查询（类别不随改写漂移）。
    # 实测参考：无门控替换式改写 EXT recall 0.886→0.75（改写伤害），门控+双路后应恢复。
    llm_rewrite_enabled: bool = True

    # G1/R6#2/#3（认证安全 · 通用限流）：消费方 backend/app/core/ratelimit.py
    #   覆盖域：auth / asr（含 /api/v1/guard）/ search（先覆盖三域，其余域按需登记）
    #   维度：client_ip + user（Authorization Bearer 解析；无/坏 token 仅 IP 维度）
    #   窗口：固定窗口 INCR+EXPIRE（rate_limit_window 秒）；Redis 故障降级进程内计数，不 500
    #   白名单：rate_limit_whitelist（逗号分隔 IP）直接放行；
    #   rate_limit_trust_proxy=True 时优先 X-Forwarded-For（仅部署在可信反向代理后开启）
    rate_limit_enabled: bool = True
    rate_limit_trust_proxy: bool = False
    rate_limit_whitelist: str = ""
    rate_limit_window: int = 60
    rate_limit_auth_ip: int = 120          # auth 域：同 IP / 窗口
    rate_limit_auth_user: int = 300        # auth 域：同用户 / 窗口
    rate_limit_asr_ip: int = 20            # asr+guard 域：同 IP / 窗口
    rate_limit_asr_user: int = 40          # asr+guard 域：同用户 / 窗口
    rate_limit_search_ip: int = 60         # search 域：同 IP / 窗口
    rate_limit_search_user: int = 120      # search 域：同用户 / 窗口


def _apply_production_safety(settings: Settings) -> Settings:
    """生产环境安全兜底（P0-1，审查 H1/S4-四-3）：

    1. JWT：禁止默认密钥（公开字符串，任何人都可伪造 token）——dev/test 保留默认值。
    2. Refresh HMAC：禁止默认密钥（G1/R6#8——与 jwt_secret 隔离的 refresh 哈希密钥，
       DB 泄漏场景下防止攻击者用公开默认值离线爆破/构造哈希）。
    3. Mock：强制 mock_external_ai=False——漏配环境变量的新部署若沿用默认 True，
       短信验证码 mock 直返会造成任意手机号账户接管（认证绕过），必须 fail-closed。
    """
    import logging

    if settings.app_env != "production":
        return settings
    if settings.jwt_secret == "change-me-32-bytes-min-secret-0000":
        raise RuntimeError(
            "生产环境必须配置 JWT_SECRET（当前为默认值，存在伪造 token 风险）——"
            "请在 backend/.env 设置强随机密钥（≥32 字节）"
        )
    if settings.refresh_token_hmac_key == "change-me-refresh-hmac-key-0000000000":
        raise RuntimeError(
            "生产环境必须配置 REFRESH_TOKEN_HMAC_KEY（当前为默认值）——"
            "请设置与 JWT_SECRET 独立的强随机密钥（HMAC-SHA256 密钥隔离）"
        )
    # Validate at startup in production, even if no profile endpoint is called.
    # Import locally to keep the configuration module free of crypto cycles.
    from base64 import b64decode
    from binascii import Error as Base64Error
    try:
        enc_key = b64decode(settings.profile_field_encryption_key, validate=True)
        hash_key = b64decode(settings.profile_field_hmac_key, validate=True)
    except (ValueError, Base64Error) as exc:
        raise RuntimeError("生产环境必须配置两把独立的 PROFILE_FIELD_* 密钥") from exc
    if len(enc_key) != 32 or len(hash_key) != 32 or enc_key == hash_key:
        raise RuntimeError("生产环境 PROFILE_FIELD_* 密钥须为两把不同的 32 字节随机值")
    if settings.mock_external_ai:
        logging.getLogger("yishu.config").warning(
            "生产环境强制关闭 mock_external_ai（防 mock 验证码/假凭证直返）——"
            "请在 backend/.env 显式设置 MOCK_EXTERNAL_AI=false"
        )
        settings.mock_external_ai = False
    return settings


def resolve_agent_inbound_token(cfg: Settings) -> str:
    """解析 agent 入站密钥：专用配置优先，缺失回退出站密钥（向后兼容）。

    拆分密钥是安全目标；回退是为了不打断既有部署。回退时调用方（deps）与启动
    阶段都会打 WARN，确保这条兼容路径是"看得见的债"，不是静默的永久状态。
    """
    return cfg.agent_service_token_inbound or cfg.agent_service_token


@lru_cache
def get_settings() -> Settings:
    return _apply_production_safety(Settings())


settings = get_settings()

# 启动期可观测：入站密钥未独立配置、但旧出站密钥已配置 ⇒ 两方向共用一把钥匙。
if settings.agent_service_token and not settings.agent_service_token_inbound:
    logging.getLogger("yishu.config").warning(
        "AGENT_SERVICE_TOKEN_INBOUND 未配置：agent 入站通道当前回退复用出站 "
        "AGENT_SERVICE_TOKEN（向后兼容）。请在 backend/.env 设置独立随机值，"
        "避免任一方向泄漏同时打开两扇门。"
    )
