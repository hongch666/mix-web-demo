class Defaults:
    """
    配置默认值类 — TTL、权重、超时
    """

    # ===== 缓存 =====

    L1_CACHE_TTL: int = 300
    """L1 本地内存缓存的默认 TTL（秒），即 5 分钟，子类可覆盖"""
    L2_CACHE_TTL: int = 86400
    """L2 Redis 缓存的 TTL（秒），即 1 天"""
    L1_CACHE_MAX_ENTRIES: int = 512
    """L1 本地缓存的最大条目数，键分片缓存按此上限淘汰最旧条目，键数量大的子类需自行覆盖"""
    AI_USER_CACHE_TTL: int = 3600
    """AI 用户列表的 L2 缓存 TTL（秒），AI 用户由 Spring 侧初始化且变更极少，用短 TTL 兜住改名与新增"""

    # ===== Redis 扫描删除 =====

    REDIS_SCAN_DELETE_BATCH_SIZE: int = 500
    """按模式删除缓存键时每批 DEL 的键数量：SCAN 游标攒满一批就删除，避免单条命令携带过多参数阻塞主线程"""

    # ===== 分布式锁 =====

    LOCK_TASK_WAIT_INTERVAL_SECONDS: float = 0.1
    """手动触发任务等待前一个任务释放分布式锁时的重试间隔（秒）"""
    LOCK_TASK_MANUAL_WAIT_SECONDS: float = 30.0
    """手动触发任务等待分布式锁的最长时间（秒），超时后明确报错而不堆积后台任务"""
    LOCK_HEARTBEAT_RATIO: float = 0.3
    """长任务持锁时的续期间隔占锁 TTL 的比例，避免 TTL 到期后跨实例重叠执行"""
    LOCK_DEFAULT_WAIT_SECONDS: float = 10.0
    """未显式指定 max_wait_seconds 时阻塞等待分布式锁的默认上限（秒），禁止隐式无限等锁"""
    LOCK_SYNC_EVENT_WAIT_SECONDS: float = 5.0
    """MQ 精确同步消费等待本地与 Redis 任务锁的最大时长（秒），超时抛 DistributedLockTimeoutError 交给重投"""
    LOCK_HEARTBEAT_MAX_FAILURES: int = 3
    """心跳续期连续抛异常达到该次数后判定锁已丢失，退出上下文时向业务层报错"""
    LOCK_CANCEL_SETTLE_TIMEOUT_SECONDS: float = 1.0
    """分布式锁抢锁超时或取消后，等待内部抢锁协程完成取消收尾并补偿释放的有界时长（秒）"""
    AI_COMMENT_TASK_LOCK_PREFIX: str = "ai:comment:task:"
    """文章 AI 评论进程串行锁的键前缀，按文章 ID 隔离同一文章的并发生成"""
    AI_COMMENT_TASK_TIMEOUT_SECONDS: float = 600.0
    """单篇文章 AI 评论后台任务的总超时时间（秒）"""

    # ===== 停机与消费收尾 =====

    LIFESPAN_BACKGROUND_DRAIN_TIMEOUT_SECONDS: float = 30.0
    """停机时等待在途后台任务结束的最大时长（秒）"""
    LIFESPAN_BACKGROUND_DRAIN_GRACE_SECONDS: float = 5.0
    """停机取消超时后台任务后等待其退出的宽限时长（秒），宽限期后不再无界等待"""
    MQ_CONSUMER_STOP_TIMEOUT_SECONDS: float = 10.0
    """MQ 消费者停止时等待在途消息处理回调完成的最大时长（秒），超时记录告警后关闭监听通道"""

    # ===== 远程调用边界 =====

    MONGODB_QUERY_MAX_LIMIT: int = 50
    """NestJS /mongo-tools/internal/query 的 limit 上界，需与 QueryMongoDto 的 @Max 一致"""
    MONGODB_AGGREGATE_MAX_DOCS: int = 100
    """NestJS /mongo-tools/internal/aggregate 返回结果条数上限"""
    MONGODB_AGGREGATE_MAX_STAGES: int = 6
    """MongoDB 聚合管道的阶段数上限"""
    MONGODB_AGGREGATE_STAGES: tuple[str, ...] = (
        "$match",
        "$project",
        "$addFields",
        "$group",
        "$sort",
        "$limit",
        "$count",
        "$unwind",
    )
    """允许的聚合阶段白名单，需与 NestJS MongoTools.ALLOWED_AGGREGATE_STAGES 一致"""

    # ===== 饼图扇区 =====

    PIE_MAX_SLICES: int = 20
    """饼图接口返回的扇区数上限（含「其他」），超出时把占比最小的尾部合并为「其他」"""
    PIE_OTHER_ID: int = 0
    """饼图「其他」扇区使用的占位 ID，真实业务 ID 均为正数不会冲突"""

    # ===== 权限 =====

    SYSTEM_USER_ID: int = -1
    """无登录用户时的系统调用身份，与内部令牌 userId=-1 的语义一致"""

    # ===== 图谱搜索权重配置 =====

    GRAPH_TAG_INTEREST_WEIGHT: float = 0.35
    """图谱召回中用户标签兴趣的权重"""
    GRAPH_FOLLOWED_AUTHOR_WEIGHT: float = 0.25
    """图谱召回中已关注作者的权重"""
    GRAPH_SAME_SUB_CATEGORY_WEIGHT: float = 0.20
    """图谱召回中同一子分类的权重"""
    GRAPH_CANDIDATE_SIMILARITY_WEIGHT: float = 0.20
    """图谱召回中候选相似度的权重"""
    GRAPH_KEYWORD_TAG_WEIGHT: float = 0.20
    """图谱召回中关键词命中标签的权重"""
    GRAPH_SEARCH_CANDIDATE_LIMIT: int = 200
    """图谱召回候选上限，需不小于 GoZero 侧 SEARCH_GRAPH_CANDIDATE_LIMIT"""
    GRAPH_RECALL_WEIGHT: float = 0.30
    """图谱扩召回（候选集之外的相关文章）的分数权重"""
    GRAPH_RECALL_LIMIT: int = 10
    """单次请求允许补充到候选集之外的图谱召回文章条数上限，需与 GoZero 侧 SEARCH_GRAPH_RECALL_MAX 对齐"""
    GRAPH_SIGNAL_NEGATIVE_CACHE_TTL: int = 60
    """图谱信号空结果的负缓存秒数，避免无信号文章每个请求都重复回源"""

    # ===== 向量搜索配置 =====

    VECTOR_SEARCH_ENABLED: bool = True
    """是否启用向量语义增强"""
    VECTOR_SEARCH_CANDIDATE_LIMIT: int = 200
    """向量召回候选上限，需不小于 GoZero 侧 SEARCH_VECTOR_CANDIDATE_LIMIT"""
    VECTOR_SEARCH_FETCH_MULTIPLIER: int = 4
    """向量检索时放大取回的倍数"""
    VECTOR_SEARCH_MAX_MATCHED_CHUNKS: int = 2
    """单篇文章最多返回的匹配片段数"""
    VECTOR_SEARCH_MIN_SCORE: float = 0.3
    """向量相似度下限，低于该值不计入语义分"""
    VECTOR_SEARCH_SCORE_MODE: str = "distance"
    """向量检索原始分的语义，PGVector 的 similarity_search_with_score 返回余弦距离，故默认按 distance 折算为相似度"""

    # ===== 搜索权重=====

    SEARCH_ES_SCORE_WEIGHT: float = 0.25
    """ES BM25 相关度权重"""
    SEARCH_AI_RATING_WEIGHT: float = 0.15
    """AI 评分权重"""
    SEARCH_USER_RATING_WEIGHT: float = 0.10
    """用户评分权重"""
    SEARCH_VIEWS_WEIGHT: float = 0.08
    """阅读量权重"""
    SEARCH_LIKES_WEIGHT: float = 0.08
    """点赞量权重"""
    SEARCH_COLLECTS_WEIGHT: float = 0.08
    """收藏量权重"""
    SEARCH_AUTHOR_FOLLOW_WEIGHT: float = 0.04
    """作者关注数权重"""
    SEARCH_RECENCY_WEIGHT: float = 0.22
    """新鲜度权重"""
    SEARCH_VECTOR_SCORE_WEIGHT: float = 0.25
    """向量语义分融合权重"""
    SEARCH_GRAPH_SCORE_WEIGHT: float = 0.20
    """图谱增强分融合权重"""
    SEARCH_HYBRID_MIN_ES_WEIGHT: float = 0.55
    """融合排序时 ES 分的最低保底权重"""
    SEARCH_MAX_VIEWS_NORMALIZED: float = 10000.0
    """阅读量归一化上限"""
    SEARCH_MAX_LIKES_NORMALIZED: float = 1000.0
    """点赞量归一化上限"""
    SEARCH_MAX_COLLECTS_NORMALIZED: float = 1000.0
    """收藏量归一化上限"""
    SEARCH_MAX_FOLLOWS_NORMALIZED: float = 5000.0
    """关注数归一化上限"""
    SEARCH_RECENCY_DECAY_DAYS: int = 30
    """新鲜度衰减天数，控制时间权重的衰减速度"""

    # ===== 参考资料提取器 =====

    TEMP_PDF_PATH_TEMPLATE: str = "/tmp/temp_pdf_{}_{}.pdf"
    """参考资料 PDF 临时文件路径模板，占位依次为 URL 哈希与请求唯一 UUID"""
    EXTRACTOR_REQUEST_HEADERS: dict = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }
    """抓取外部参考资料时携带的请求头，只声明 httpx 内置可解码的编码，避免拿到 br 压缩体后正文乱码"""

    EXTRACTOR_NOISE_PATTERNS: list[str] = [
        r"<!--.*?-->",
        r"<script.*?</script>",
        r"<style.*?</style>",
        r"<advertisement.*?</advertisement>",
        r"\s+(?:Click|Buy|Share|Like|Follow|Subscribe)\s+",
        r"(?:Advertisement|广告|赞助|推广):?",
        r"(?:Copyright|©|®|™)",
    ]
    """正文提取前必定剔除的噪音正则，覆盖注释、脚本、样式与广告文案"""

    EXTRACTOR_LAYOUT_PATTERNS: list[str] = [
        r"<nav.*?</nav>",
        r"<footer.*?</footer>",
        r"<header.*?</header>",
        r"<aside.*?</aside>",
        r'class=".*?ad.*?"[^>]*>.*?</[^>]*>',
        r'class=".*?nav.*?"[^>]*>.*?</[^>]*>',
        r'class=".*?sidebar.*?"[^>]*>.*?</[^>]*>',
        r'id=".*?ad.*?"[^>]*>.*?</[^>]*>',
    ]
    """布局噪音正则，标签未闭合导致跨度异常时保留原内容以免误删正文"""

    EXTRACTOR_CONTENT_SELECTORS: list[str] = [
        r"<article\b[^>]*>.*?</article>",
        r"<main\b[^>]*>.*?</main>",
        r"<div\b[^>]*class=\"[^\"]*(?:markdown-body|doc-content|article-content|post-content|entry-content)[^\"]*\"[^>]*>.*?</div>",
    ]
    """正文容器候选正则，命中后优先在容器内取正文而不是整页"""

    EXTRACTOR_CONTENT_MIN_LENGTH: int = 200
    """正文容器内纯文本的最低字符数，低于该值回退整页文本"""

    EXTRACTOR_NOISE_MAX_SPAN: int = 20000
    """块级噪音正则允许的最大匹配跨度，超过该跨度视为标签未闭合并保留原内容"""

    EXTRACTOR_MIN_CONTENT_LENGTH: int = 100
    """抓取后正文的最低字符数，低于该值视为未取到正文并放弃该参考文本"""

    EXTRACTOR_CODE_LINE_PATTERN: str = (
        r"(?:\bfunction\b\s*[\w$]*\s*\(|\bvar\b\s+\w+\s*=|\bconst\b\s+\w+\s*=|"
        r"\blet\b\s+\w+\s*=|\w+\s*=>|window\.|document\.|JSON\.parse|localStorage|"
        r"addEventListener|__\w+__|;\s*\}\s*$|\}\s*\(\s*\))"
    )
    """识别脚本片段的正则，命中后该句子不参与关键要点抽取"""

    # ===== 流式对话协议 =====

    STREAM_TYPE_THINKING: str = "thinking"
    """内部流式生成器的思考中消息类型"""
    STREAM_TYPE_CONTENT: str = "content"
    """内部流式生成器的正文增量消息类型"""
    STREAM_TYPE_ERROR: str = "error"
    """内部流式生成器的错误消息类型"""
    STREAM_TYPE_DONE: str = "done"
    """内部流式生成器的结束消息类型"""
    STREAM_DONE_SENTINEL: str = "[DONE]"
    """OpenAI 兼容分片的结束哨兵"""
    STREAM_OPENAI_CHUNK_OBJECT: str = "chat.completion.chunk"
    """OpenAI 兼容分片的 object 字段取值"""
    STREAM_OPENAI_COMPLETION_ID_PREFIX: str = "chatcmpl-"
    """OpenAI 兼容分片的 completion id 前缀"""
    STREAM_OPENAI_ASSISTANT_ROLE: str = "assistant"
    """OpenAI 兼容分片中的助手角色名"""
    STREAM_OPENAI_FINISH_REASON_STOP: str = "stop"
    """OpenAI 兼容分片的正常结束原因"""

    # ===== 聊天上下文估算与裁剪参数 =====

    AI_CHAT_CONTEXT_MESSAGE_OVERHEAD_TOKENS: int = 4
    """单条消息在对话模板中的固定 token 开销，覆盖角色标记与分隔符"""
    AI_CHAT_CONTEXT_MIN_ROUND_TOKENS: int = 64
    """仅剩一轮对话时允许的最小 token 额度"""
    AI_CHAT_CONTEXT_NON_CJK_CHARS_PER_TOKEN: int = 4
    """非 CJK 字符的 token 估算比例，按 4 字符 1 token 计"""
    AI_CHAT_CONTEXT_TRUNCATED_SUFFIX: str = "..."
    """上下文裁剪后追加的标记，便于模型感知内容已截断"""

    # ===== 统一响应文案 =====

    RESPONSE_MSG_SUCCESS: str = "success"
    """统一成功响应的默认 msg 取值"""

    RESPONSE_MSG_ERROR: str = "error"
    """统一错误响应的默认 msg 取值"""
