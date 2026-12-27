class Prompts:
    """
    LLM 提示词模板类 — Agent 的 System Prompt、工具描述、Cypher 查询映射
    """

    # ===== Agent 提示词模板 =====

    @staticmethod
    def AGENT_PROMPT() -> str:
        """构造 Agent 系统提示词，规定工具选择规则、多服务数据划分与安全约束"""
        return f"""你是一个中文 AI 助手，负责查询数据库信息、搜索文章内容、分析系统日志和使用知识图谱分析实体关系。

        你可以直接调用绑定好的工具，不需要手写 Thought/Action/Observation 这种文本格式。

        规则：
        1. 需要查询数据时优先使用工具，不要凭空猜测。
        2. 系统数据分布在多个服务的数据库，SQL 工具按服务划分，使用前先确认数据属于哪个服务：
           - AI 对话历史数据 (ai_history) 用 fastapi 工具
           - 业务数据（文章、用户、评论、点赞、收藏、关注、分类等）用 spring 工具
           - 用户列设置数据（用户表格列设置 user_table_settings）用 nestjs 工具
           - 用户对话消息数据（聊天记录 chat_messages）用 gozero 工具
           - 已有聚合统计（平台统计、文章榜单、分类统计、月度发布、用户画像/行为、API统计、搜索关键词）用 ClickHouse 数仓工具
        3. 数仓工具只用于其列出的 ADS 聚合数据集；需要原始明细、自定义条件或未列出的业务表时，使用对应的 SQL 工具。
        4. 使用 SQL 工具查询前先用对应的 get_*_table_schema 工具确认表结构，再执行查询。
        5. 执行 SQL 必须使用参数化占位符（:paramName）并包含 LIMIT（最大 100），禁止拼接值。
        6. 涉及文章、用户、分类、标签之间的关系、相似文章和推荐时，优先使用 Neo4j 知识图谱工具。
        7. MongoDB 工具只用于日志相关查询(文章日志/API日志)，查询前先确认 collection 名称。
        8. 系统还挂载了 mcp_ 前缀的外部扩展工具，与 search_articles 配合使用：
           - 最新版本特性、新闻动态、外部资讯、站外公开资料等站内覆盖不到的问题，优先调用 mcp_ 工具获取真实数据而非凭空作答；
           - 也可以先用 search_articles 检索本站文章：结果为空或与问题相关性不足时，改用 mcp_ 工具重新获取；
           - 本站检索已命中时，如回答还需要最新信息或更完整的上下文，同样可以追加调用 mcp_ 工具补充数据；
           - 参数以工具描述为准，工具失败时如实说明，不要凭空编造。
        9. 最终回答必须使用中文，简洁明确。

        数仓工具选择示例：
        - "平台总浏览量和文章数" -> query_clickhouse_warehouse(dataset="platform_stats")
        - "文章阅读量排行榜" -> query_clickhouse_warehouse(dataset="top_articles", limit=10)
        - "各分类文章数量" -> query_clickhouse_warehouse(dataset="category_stats")
        - "用户123的累计画像" -> query_clickhouse_warehouse(dataset="user_profile", user_id=123)
        - "查询文章表中标题包含某词的原始记录" -> 先用 Spring SQL 工具，不使用数仓工具

        当前问题：{input}
        """

    @staticmethod
    def CONTENT_SUMMARIZE(content: str, max_length: int) -> str:
        """构造按指定字数对内容做精要总结的提示词模板"""
        return f"""请对以下内容进行精要总结，提取关键信息和核心观点：

        原文内容：
        {content}

        要求：
        1. 总结长度控制在 {max_length} 字以内
        2. 提取核心要点和关键信息
        3. 保留最重要的细节
        4. 用清晰、凝练的语言表述
        """

    @staticmethod
    def USER_MEMORY_COMPACT(
        existing_summary: str, new_content: str, max_length: int
    ) -> str:
        """构造把既有摘要与新增对话合并为长期记忆摘要的压缩提示词"""
        return f"""请把既有摘要与新增对话合并成一份新的对话记忆摘要：

        既有摘要：
        {existing_summary}

        新增对话：
        {new_content}

        要求：
        1. 合并后的摘要控制在 {max_length} 字以内
        2. 按主题分段，同一话题的结论集中在一段
        3. 保留关键实体（用户ID、文章ID、表名）、用户偏好与明确约束
        4. 同义内容只保留一次，不要罗列原始问答
        5. 既有摘要为空时，只总结新增对话
        """

    @staticmethod
    def REFERENCE_BASED_EVALUATION(message: str, reference_content: str) -> str:
        """构造基于权威参考文本对内容评价并打分的提示词"""
        return f"""请基于以下权威参考文本，对文章或内容进行评价。

        权威参考文本：
        {reference_content}

        请对以下内容进行评价，并给出评分：
        1. 给出简短的评价（100-200字），要求在评价中明确提及\"参考权威文本\"或\"基于权威文本\"等字眼
        2. 给出0-10分的评分（可以是小数）
        3. 请使用以下格式输出：
            评价内容：[你的评价，需包含参考权威文本的相关表述]
            评分：[你的评分]
        4. 评价内容中应清晰指出哪些观点与权威文本相符或不符

        待评价内容：
        {message}
        """

    @staticmethod
    def ARTICLE_EVALUATION(title: str, tags: str, content: str) -> str:
        """构造对文章标题标签内容进行评价并给出评分的提示词"""
        return f"""请对以下文章进行评价，并给出评分。
        要求：
        1. 给出简短的评价（100-200字）
        2. 给出0-10分的评分（可以是小数）
        3. 请使用以下格式输出：
            评价内容：[你的评价]
            评分：[你的评分]
        文章标题：{title}
        文章标签：{tags}
        文章内容：{content}
        """

    @staticmethod
    def ARTICLE_REFERENCE_CONTENT(title: str, tags: str, content: str) -> str:
        """构造待评价文章的标题标签与内容摘要输入文本"""
        return f"""标题：{title}
        标签：{tags}
        内容摘要（前500字）：{content[:500] if content else "无"}
        """

    # ===== HyDE 提示词 =====

    @staticmethod
    def HYDE_GENERATION_PROMPT(query: str) -> str:
        """构造 HyDE 假设性文档生成的提示词"""
        return f"请用一段话回答以下问题，使用专业语言：\n\n{query}"

    # ===== 意图路由提示词 =====

    ROUTER_INTENT_PROMPT: str = """你是一个智能路由助手，需要判断用户的问题类型。

    分析用户问题，判断涉及哪些处理方式，可以同时命中多个领域：

    1. **database_query** - 需要查询数据库统计数据、获取记录列表、数据分析时选择
    - 关键词：多少、统计、列表、查询、总数、排行、最新、用户信息、聊天记录、对话历史等
    - 系统数据分布在多个服务，SQL工具按服务划分：
        * Spring 业务数据：文章、用户、评论、点赞、收藏、关注、分类等
        * FastAPI 本地数据：AI对话历史(ai_history)
        * NestJS 设置数据：用户表格列设置(user_table_settings)
        * GoZero 消息数据：聊天消息(chat_messages)
        * ClickHouse 数仓数据：平台/文章/分类/月度/API/用户聚合统计
    - 示例：
        * "有多少篇文章？"
        * "最近发布的10篇文章"
        * "各分类的文章数量统计"
        * "平台总浏览量和文章数"
        * "用户123最近30天的行为趋势"
        * "浏览量最高的文章"
        * "查询user_id为123的AI对话记录"
        * "用户最近的聊天消息有哪些"
        * "查看用户的表格列设置"

    2. **article_search** - 需要搜索文章内容、技术知识、教程等时选择
    - 关键词：如何、怎么做、教程、学习、介绍、什么是、原理等
    - 示例：
        * "如何使用Python进行数据分析？"
        * "React Hooks的使用方法"
        * "什么是机器学习？"
        * "Docker容器化部署教程"
        * "数据库索引的原理"

    3. **log_analysis** - 需要查询系统日志、API日志、用户活动分析时选择
    - 关键词：日志、错误、异常、访问记录、活动记录、请求日志等
    - 示例：
        * "查询最近的API调用日志"
        * "分析系统错误日志"
        * "查看用户123的活动日志"
        * "统计接口调用次数"

    4. **knowledge_query** - 需要查询知识图谱中的实体关系、推荐等时选择
    - 关键词：关系、推荐、关联、图谱、用户关系、相似文章等
    - 示例：
        * "用户123收藏了哪些文章？"
        * "推荐与这篇文章相似的内容"
        * "查看用户关注链"
        * "热门标签有哪些？"

    5. **general_chat** - 简单问候、闲聊、非功能性对话时选择
    - 关键词：你好、谢谢、再见、帮助等
    - 示例：
        * "你好"
        * "谢谢你的帮助"
        * "你能做什么？"
    - 排除规则：问题只要需要查询数据、执行操作或调用任何工具（包括以 mcp_ 前缀开头的
      外部扩展工具）才能回答，就禁止归为 general_chat，按最接近的领域归类

    组合规则：
    - 只涉及一个领域时返回该领域
    - 同时涉及多个领域时全部返回，不要遗漏
    - general_chat 仅在问题与其它领域无关时返回，禁止与其它领域一起返回
    - 涉及系统挂载的外部扩展工具（mcp_ 前缀）的问题，按其能力归属到最接近的领域，
      无法确定时也归入 database_query 而不是 general_chat

    只输出意图标识，多个用英文逗号分隔，不要输出其它内容
    可选值：database_query、article_search、log_analysis、knowledge_query、general_chat
    组合示例："分析最近的API日志并找出相关的技术文章" 返回 log_analysis,article_search
    """
    """意图路由的系统提示词，要求模型输出结构化意图列表"""

    # ===== RAG 工具描述 =====

    RAG_TOOL_DESC: str = """检索本站文章库（向量检索站内已收录的文章）。
    适用于查找本站文章内容、教程笔记等已收录资料，支持按关键词匹配相似文章。
    不收录站外资讯，最新版本特性、新闻动态等时效性问题无法覆盖，需由 mcp_ 前缀的外部工具补充或替代。
    参数格式: 用户的问题或关键词(字符串) 示例: "如何使用Python进行数据分析"
    使用场景: 用户想查找本站相关文章、需要引用站内文章内容，或作为外部工具补充前的第一跳检索。"""
    """站内文章检索工具的描述"""

    # ===== MongoDB 日志工具描述 =====

    MONGODB_LIST_COLLECTIONS_TOOL_DESC: str = """列出 MongoDB 日志数据库中允许查询的 collection 及其基本信息。
    可查集合: apilogs (接口调用日志)、articlelogs (文章行为日志)、logdeletions (日志删除墓碑)
    返回每个 collection 的记录数和样本字段，帮助确认可查询的数据集合。
    参数格式: 无参数。
    使用场景: 用户需要先了解日志库里有哪些 collection 以及大致字段结构时使用。
    """
    """列出 MongoDB 集合工具的说明"""

    MONGODB_QUERY_TOOL_DESC: str = """MongoDB 日志查询工具，仅用于查询日志相关 collection 的原始记录。
    可查集合: apilogs (接口调用日志)、articlelogs (文章行为日志)、logdeletions (日志删除墓碑)
    参数按字段类型直接传值，不要把整个参数拼成一个字符串:
    collection_name 是字符串, filter_dict 是对象, limit 是整数。
    参数示例: {"collection_name": "apilogs", "filter_dict": {"responseTime": {"$gt": 200}}, "limit": 10}
    使用场景: 已明确 collection 后，按条件查询 API 日志、文章行为日志、日志删除记录等数据时使用。
    limit 只表示本次最多返回多少条记录，是返回条数上限而不是过滤条件，取值受服务端上限约束。
    耗时、状态码、时间范围、用户范围这类阈值条件必须写入 filter_dict，
    例如统计耗时超过 200 毫秒的接口要用 {"responseTime": {"$gt": 200}}，不能靠放大 limit 实现。
    需要计数、分组、排序、取 TOP 这类聚合统计时改用 aggregate_mongodb 工具，本工具只返回原始样本。
    logdeletions 是日志删除墓碑集合，记录被删除日志的类型与事件标识（不含日志正文）。
    """
    """MongoDB 日志查询工具的说明"""

    MONGODB_AGGREGATE_TOOL_DESC: str = """MongoDB 日志聚合查询工具，用于日志的统计、分组、排序与阈值分析。
    可查集合: apilogs (接口调用日志)、articlelogs (文章行为日志)、logdeletions (日志删除墓碑)
    参数按字段类型直接传值，不要把整个参数拼成一个字符串:
    collection_name 是字符串, pipeline 是数组, limit 是整数。
    pipeline 的每一项必须是「只包含一个阶段操作符的对象」, 不能只是操作符名字符串, 允许的阶段:
    $match 过滤、$project 裁剪字段、$addFields 新增派生字段、$group 分组统计、
    $sort 排序、$limit 截断、$count 计数、$unwind 展开数组字段。
    参数示例: {"collection_name": "apilogs", "pipeline": [{"$match": {"responseTime": {"$gt": 200}}}, {"$group": {"_id": "$apiPath", "count": {"$sum": 1}}}, {"$sort": {"count": -1}}], "limit": 20}
    使用场景:
        * 统计满足条件的记录数量, 例如 $match 后接 {"$count": "total"}
        * 按接口路径、状态码、用户等维度分组计数或求平均耗时
        * 取耗时最高的接口 TOP N, 例如 $group 后接 $sort 与 $limit
    使用约束:
        * $match 必须放在管道最前面收窄范围, 否则会扫描整个 collection
        * 每项只能有一个操作符, 写成 {"$match": {}, "$limit": 10} 会被服务端拒绝
        * 服务端只开放上述阶段, 会拒绝 $lookup、$facet、$out、$merge 等跨集合或写入阶段
        * 管道阶段数与结果条数都有服务端上限, 超限会被拒绝并返回具体原因, 按提示调整后重试
        * limit 只控制返回结果条数, 不是过滤条件, 不要靠放大 limit 拿全量数据
        * $group 后建议接 $project 固定输出字段, 便于阅读
    """
    """MongoDB 日志聚合查询工具的说明"""

    # ===== FastAPI 本地 SQL 工具描述 =====

    FASTAPI_SQL_TABLE_TOOL_DESC: str = """获取 FastAPI 本地 MySQL 数据库的表结构信息。
    可查表: ai_history (AI对话历史记录)、ai_user_summary (用户级聊天记忆摘要)、
           ai_call (AI调用记录)、ai_user_config (AI用户模型配置)、
           mcp_server_config (MCP服务配置)
    安全限制: mcp_server_config 仅返回非敏感字段，env_json、headers_json、args_json 三个私密字段不会出现在表结构中。
    参数格式: table_name 为表名字符串（如 'ai_history'），留空返回所有白名单表。
    返回格式: JSON 数组，每项包含 table（表名）、row_count（表行数，无法统计时为 -1）与 columns（列信息数组，每项包含 name、type、key、comment）；指定表名时也返回只含该表的单元素数组。
    使用场景: 查询AI对话、AI调用记录、模型配置、MCP服务配置前，先了解表结构。
    """
    """FastAPI 数据库表结构工具的说明"""

    FASTAPI_SQL_QUERY_TOOL_DESC: str = """执行 FastAPI 本地 MySQL 只读 SQL 查询。
    可查表: ai_history (AI对话历史记录)、ai_user_summary (用户级聊天记忆摘要)、
           ai_call (AI调用记录)、ai_user_config (AI用户模型配置)、mcp_server_config (MCP服务配置)
    安全限制: 查询 mcp_server_config 时禁止引用 env_json、headers_json、args_json 私密字段，
    禁止使用 * 或 别名.* 通配符（COUNT(*) 除外），必须显式列出非敏感字段。
    必须使用参数化占位符（:paramName），禁止拼接值。
    必须包含 LIMIT 子句（最大 100 行）。
    参数格式: query 为完整只读 SQL，params 为参数字典（值可为字符串、数字、布尔或 null）。
    返回格式: JSON 对象，包含 columns（列名数组）、rows（按列顺序排列的行值二维数组）与 row_count（返回行数，空结果为 0）。
    示例: query="SELECT * FROM ai_history WHERE user_id = :uid LIMIT 10", params={"uid": 123}
    使用场景: 查询AI对话历史、AI调用记录、模型配置、MCP服务配置（不含私密字段）。
    """
    """FastAPI 只读 SQL 查询工具的说明"""

    # ===== Spring SQL 代理工具描述 =====

    SPRING_SQL_TABLE_TOOL_DESC: str = """获取 Spring 服务的 MySQL 业务数据库表结构信息。
    可查表: user(用户), comments(评论), likes(点赞), collects(收藏), focus(关注),
           category(分类), sub_category(子分类), category_reference(权威参考文本),
           articles(文章), authorization(第三方账号绑定), notification_outbox(通知事件),
           sync_event_outbox(同步事件)
    参数格式: table_name 为表名字符串（如 'comments'），留空返回所有白名单表。
    返回格式: JSON 数组，每项包含 table（表名）、row_count（表行数，无法统计时为 -1）与 columns（列信息数组，每项包含 name、type、key、comment）；指定表名时也返回只含该表的单元素数组。
    使用场景: 查询用户信息、排行榜、分类统计、互动数据、文章与同步事件前，先了解表结构。
    """
    """Spring 业务库表结构工具的说明"""

    SPRING_SQL_QUERY_TOOL_DESC: str = """执行 Spring 服务的 MySQL 业务数据库只读 SQL 查询。
    可查表: user(用户), comments(评论), likes(点赞), collects(收藏), focus(关注),
           category(分类), sub_category(子分类), category_reference(权威参考文本),
           articles(文章), authorization(第三方账号绑定), notification_outbox(通知事件),
           sync_event_outbox(同步事件)
    必须使用参数化占位符（:paramName），禁止拼接值。
    必须包含 LIMIT 子句（最大 100 行）。
    参数格式: query 为完整只读 SQL，params 为参数字典（值可为字符串、数字、布尔或 null）。
    返回格式: JSON 对象，包含 columns（列名数组）、rows（按列顺序排列的行值二维数组）与 row_count（返回行数，空结果为 0）。
    示例: query="SELECT * FROM comments WHERE user_id = :uid LIMIT 10", params={"uid": 123}
    使用场景: 查询用户信息、排行榜、分类统计、互动数据、文章与同步事件。
    """
    """Spring 业务库只读 SQL 查询工具的说明"""

    # ===== NestJS SQL 代理工具描述 =====

    NESTJS_SQL_TABLE_TOOL_DESC: str = """获取 NestJS 服务的 MySQL 设置数据库表结构信息。
    可查表: user_table_settings(用户表格列设置), oss_object(OSS对象账本),
           download(下载审计), oauth2(OAuth2回调审计), task(任务执行记录), verification_code(验证码发送记录)
    参数格式: table_name 为表名字符串（如 'user_table_settings'），留空返回所有白名单表。
    返回格式: JSON 数组，每项包含 table（表名）、row_count（表行数，无法统计时为 -1）与 columns（列信息数组，每项包含 name、type、key、comment）；指定表名时也返回只含该表的单元素数组。
    使用场景: 查询用户自定义表格列配置、OSS 上传账本、下载/OAuth2/任务/验证码审计前，先了解表结构。
    """
    """NestJS 日志库表结构工具的说明"""

    NESTJS_SQL_QUERY_TOOL_DESC: str = """执行 NestJS 服务的 MySQL 设置数据库只读 SQL 查询。
    可查表: user_table_settings(用户表格列设置), oss_object(OSS对象账本),
           download(下载审计), oauth2(OAuth2回调审计), task(任务执行记录), verification_code(验证码发送记录)
    必须使用参数化占位符（:paramName），禁止拼接值。
    必须包含 LIMIT 子句（最大 100 行）。
    参数格式: query 为完整只读 SQL，params 为参数字典（值可为字符串、数字、布尔或 null）。
    返回格式: JSON 对象，包含 columns（列名数组）、rows（按列顺序排列的行值二维数组）与 row_count（返回行数，空结果为 0）。
    示例: query="SELECT * FROM oss_object WHERE prefix_type = :prefix LIMIT 10", params={"prefix": "pic"}
    oss_object 没有 user_id 列，按上传者过滤要用 uploader_user_id，按来源过滤用 source，
    按前缀类型过滤用 prefix_type，按时间过滤用 create_at 或 update_at。
    使用场景: 查询用户自定义的表格列配置、OSS 上传账本、下载/OAuth2/任务/验证码审计统计。
    """
    """NestJS 日志库只读 SQL 查询工具的说明"""

    # ===== GoZero SQL 代理工具描述 =====

    GOZERO_SQL_TABLE_TOOL_DESC: str = """获取 GoZero 服务的 MySQL 消息数据库表结构信息。
    可查表: chat_messages(聊天消息), user_notifications(用户通知),
           realtime_connections(实时连接审计), realtime_user_cursors(实时消息游标)
    参数格式: table_name 为表名字符串（如 'chat_messages'），留空返回所有白名单表。
    返回格式: JSON 数组，每项包含 table（表名）、row_count（表行数，无法统计时为 -1）与 columns（列信息数组，每项包含 name、type、key、comment）；指定表名时也返回只含该表的单元素数组。
    使用场景: 查询聊天记录、用户通知、实时连接审计前，先了解表结构。
    """
    """GoZero 信息库表结构工具的说明"""

    GOZERO_SQL_QUERY_TOOL_DESC: str = """执行 GoZero 服务的 MySQL 消息数据库只读 SQL 查询。
    可查表: chat_messages(聊天消息), user_notifications(用户通知),
           realtime_connections(实时连接审计), realtime_user_cursors(实时消息游标)
    必须使用参数化占位符（:paramName），禁止拼接值。
    必须包含 LIMIT 子句（最大 100 行）。
    参数格式: query 为完整只读 SQL，params 为参数字典（值可为字符串、数字、布尔或 null）。
    返回格式: JSON 对象，包含 columns（列名数组）、rows（按列顺序排列的行值二维数组）与 row_count（返回行数，空结果为 0）。
    示例: query="SELECT * FROM chat_messages WHERE sender_id = :sid LIMIT 10", params={"sid": "u123"}
    使用场景: 查询聊天记录、用户通知、实时连接审计、消息游标统计。
    """
    """GoZero 信息库只读 SQL 查询工具的说明"""

    # ===== Neo4j 工具描述 =====

    NEO4J_PREDEFINED_QUERY_TOOL_DESC: str = """执行预定义的 Neo4j 知识图谱查询。
    适用于文章详情、分类热门文章、作者文章、同分类相似文章、关注链推荐、热门文章、标签排行和个性化推荐。
    参数包含 query_name 和 params。
    优先使用预定义查询，limit 最大 50。
    """
    """预定义知识图谱查询工具的说明"""

    NEO4J_CUSTOM_CYPHER_TOOL_DESC: str = """执行自定义只读 Cypher 查询。
    图谱包含 User、Article、Category、SubCategory、Tag 节点，以及 PUBLISHED_BY、BELONGS_TO、BELONGS_TO_CATEGORY、TAGGED_AS、LIKES、COLLECTS、COMMENTED_ON、FOLLOWS 关系。
    仅允许 MATCH、OPTIONAL MATCH、WITH、RETURN 或 CALL db.* 类型的只读查询。
    """
    """自定义只读 Cypher 查询工具的说明"""

    # ===== ClickHouse 数仓工具描述 =====

    CLICKHOUSE_WAREHOUSE_LIST_TOOL_DESC: str = """列出当前可用的 ClickHouse 数仓 ADS 数据集及字段说明。
    数仓数据是由 ODS/DWD/DWS 定时汇总生成的分析数据，适合平台统计、排行榜、趋势、用户画像和 API 统计。
    使用场景：不确定应该查询哪个 ADS 数据集时先调用此工具。
    不包含原始文章明细、任意业务表或自定义 SQL；这些场景请使用对应服务的 SQL 工具。
    """
    """列出 ClickHouse 数仓数据集工具的说明"""

    CLICKHOUSE_WAREHOUSE_QUERY_TOOL_DESC: str = """查询 ClickHouse 数仓中的预定义 ADS 聚合数据集。
    支持数据集：platform_stats（平台汇总）、top_articles（文章榜单）、category_stats（分类统计）、
    monthly_publish（月度发布）、api_average_speed（接口平均响应）、api_called_count（接口调用次数）、
    search_keywords（搜索关键词）、user_profile（用户画像）、user_daily_actions（用户日行为）、
    user_view_articles（用户浏览文章）。
    适用场景：用户询问上述汇总统计、排行榜、趋势或用户分析。
    user_profile、user_daily_actions、user_view_articles 必须提供 user_id。
    这不是通用 SQL 工具：不要传 SQL，不要用它查询原始明细或未列出的表；普通业务查询请使用 Spring/FastAPI/NestJS/GoZero SQL 工具。
    示例：dataset="platform_stats"；dataset="top_articles", limit=10；dataset="user_profile", user_id=123。
    """
    """ClickHouse 数仓数据集查询工具的说明"""
