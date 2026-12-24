from typing import Annotated

from fastapi import Depends

from app.core.base import LoggerProtocol
from app.internal.agents import MCPServerTools
from app.internal.cache import (
    get_ai_user_config_cache,
    get_graph_candidate_cache,
    get_graph_signal_cache,
    get_mcp_config_cache,
    get_vector_query_cache,
)
from app.internal.clients import get_nestjs_client, get_spring_client
from app.internal.crud import get_ai_user_config_mapper
from app.internal.services import (
    AiChatApplicationService,
    AiChatService,
    AiHistoryService,
    AiUserAdminService,
    AlgorithmService,
    AnalyzeService,
    ApiLogService,
    GenerateService,
    GraphSearchService,
    McpAdminService,
    TaskService,
    UserService,
    VectorSearchService,
    get_ai_chat_application_service,
    get_ai_chat_service,
    get_ai_history_service,
    get_ai_user_admin_service,
    get_algorithm_service,
    get_analyze_service,
    get_apilog_service,
    get_generate_service,
    get_graph_search_service,
    get_mcp_admin_service,
    get_tag_service,
    get_task_service,
    get_user_service,
    get_vector_search_service,
)

from .caches import (
    ApiLogCalledCountCacheDep,
    ApiLogSpeedCacheDep,
    ArticleCacheDep,
    CategoryCacheDep,
    PublishTimeCacheDep,
    StatisticsCacheDep,
    UserDayCacheDep,
    UserStatsCacheDep,
    UserViewCacheDep,
    WordcloudCacheDep,
    provide_article_cache,
    provide_category_cache,
    provide_publish_time_cache,
    provide_statistics_cache,
    provide_wordcloud_cache,
)
from .clients import NestjsClientDep, SpringClientDep
from .database import DbSessionFactoryDep, provide_db_session_factory
from .llm import AiServiceRegistryDep
from .logger import LoggerDep, provide_logger
from .mappers import (
    AiHistoryMapperDep,
    AiUserSummaryMapperDep,
    ApiLogMapperDep,
    ArticleMapperDep,
    UserMapperDep,
    VectorMapperDep,
    provide_vector_store_mapper,
    resolve_article_mapper,
)
from .tools import provide_mcp_tools


def provide_algorithm_service() -> AlgorithmService:
    """装配搜索算法服务单例，无外部依赖"""
    return get_algorithm_service()


def provide_ai_chat_service(
    registry: AiServiceRegistryDep, spring_client: SpringClientDep
) -> AiChatService:
    """装配基础聊天服务单例，无外部依赖"""
    return get_ai_chat_service(registry, spring_client)


def provide_analyze_service(
    article_mapper: ArticleMapperDep,
    article_cache: ArticleCacheDep,
    category_cache: CategoryCacheDep,
    publish_time_cache: PublishTimeCacheDep,
    statistics_cache: StatisticsCacheDep,
    wordcloud_cache: WordcloudCacheDep,
    spring_client: SpringClientDep,
    nestjs_client: NestjsClientDep,
    logger: LoggerDep,
) -> AnalyzeService:
    """装配数据分析服务单例，依赖文章数仓 Mapper、五类缓存及 Spring 与 NestJS 客户端"""
    return get_analyze_service(
        article_mapper,
        article_cache,
        category_cache,
        publish_time_cache,
        statistics_cache,
        wordcloud_cache,
        spring_client,
        nestjs_client,
        logger,
    )


def resolve_analyze_service() -> AnalyzeService:
    """请求外（调度器等）复用请求链路的装配函数解析 AnalyzeService

    与 provide_analyze_service 传入同一组单例依赖与相同的参数序列，
    因此返回的是与请求路径完全相同的实例，singleflight 锁等内部状态共享
    """
    logger: LoggerProtocol = provide_logger()
    return provide_analyze_service(
        resolve_article_mapper(),
        provide_article_cache(logger),
        provide_category_cache(logger),
        provide_publish_time_cache(logger),
        provide_statistics_cache(logger),
        provide_wordcloud_cache(logger),
        get_spring_client(),
        get_nestjs_client(),
        logger,
    )


def resolve_algorithm_service() -> AlgorithmService:
    """请求外（gRPC 服务端等）复用装配层解析搜索算法服务单例"""
    return provide_algorithm_service()


def resolve_vector_search_service() -> VectorSearchService:
    """请求外（gRPC 服务端等）复用装配层解析向量检索服务单例"""
    logger: LoggerProtocol = provide_logger()
    return provide_vector_search_service(provide_vector_store_mapper(logger), logger)


def resolve_graph_search_service() -> GraphSearchService:
    """请求外（gRPC 服务端等）复用装配层解析图谱检索服务单例"""
    logger: LoggerProtocol = provide_logger()
    return provide_graph_search_service(logger)


def provide_generate_service(
    registry: AiServiceRegistryDep,
    spring_client: SpringClientDep,
    logger: LoggerDep,
) -> GenerateService:
    return get_generate_service(spring_client, logger, registry)


def provide_tag_generate_service(
    spring_client: SpringClientDep,
    logger: LoggerDep,
) -> GenerateService:
    return get_tag_service(spring_client, logger)


def provide_ai_history_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    logger: LoggerDep,
) -> AiHistoryService:
    """装配 AI 历史服务单例，依赖历史与记忆摘要 Mapper 及 Spring 客户端"""
    return get_ai_history_service(
        ai_history_mapper, spring_client, ai_user_summary_mapper, logger
    )


def provide_ai_chat_application_service(
    registry: AiServiceRegistryDep,
    history_service: Annotated[AiHistoryService, Depends(provide_ai_history_service)],
    logger: LoggerDep,
) -> AiChatApplicationService:
    return get_ai_chat_application_service(registry, history_service, logger)


def provide_api_log_service(
    nestjs_client: NestjsClientDep,
    api_log_mapper: ApiLogMapperDep,
    speed_cache: ApiLogSpeedCacheDep,
    called_count_cache: ApiLogCalledCountCacheDep,
    logger: LoggerDep,
) -> ApiLogService:
    """装配 API 日志服务单例，依赖 NestJS 客户端、数仓 Mapper 与两个结果缓存"""
    return get_apilog_service(
        nestjs_client, api_log_mapper, logger, speed_cache, called_count_cache
    )


def provide_graph_search_service(logger: LoggerDep) -> GraphSearchService:
    """装配知识图谱检索服务单例，注入单文章信号缓存与批次候选缓存，logger 由 FastAPI 依赖注入提供"""
    return get_graph_search_service(
        logger,
        signal_cache=get_graph_signal_cache(),
        candidate_cache=get_graph_candidate_cache(),
    )


def provide_user_service(
    spring_client: SpringClientDep,
    nestjs_client: NestjsClientDep,
    user_mapper: UserMapperDep,
    day_cache: UserDayCacheDep,
    stats_cache: UserStatsCacheDep,
    view_cache: UserViewCacheDep,
    logger: LoggerDep,
) -> UserService:
    """装配用户分析服务单例，依赖客户端、数仓 Mapper 与三类按键分片的分析缓存"""
    return get_user_service(
        spring_client,
        nestjs_client,
        user_mapper,
        logger,
        day_cache,
        stats_cache,
        view_cache,
    )


def provide_vector_search_service(
    vector_mapper: VectorMapperDep,
    logger: LoggerDep,
) -> VectorSearchService:
    """装配向量检索服务单例，注入检索结果缓存与向量库 Mapper"""
    return get_vector_search_service(
        vector_mapper, logger, vector_query_cache=get_vector_query_cache()
    )


def provide_task_service(
    analyze_service: Annotated[AnalyzeService, Depends(provide_analyze_service)],
    db_factory: DbSessionFactoryDep,
    spring_client: SpringClientDep,
    nestjs_client: NestjsClientDep,
) -> TaskService:
    """装配定时任务触发服务单例，依赖分析服务、MySQL 会话工厂与 Spring/NestJS 客户端"""
    return get_task_service(analyze_service, db_factory, spring_client, nestjs_client)


def resolve_task_service() -> TaskService:
    """非请求链路（gRPC Servicer 等）复用请求链路装配函数解析 TaskService 单例"""
    return provide_task_service(
        resolve_analyze_service(),
        provide_db_session_factory(),
        get_spring_client(),
        get_nestjs_client(),
    )


def provide_ai_user_admin_service(spring_client: SpringClientDep) -> AiUserAdminService:
    return get_ai_user_admin_service(
        spring_client, get_ai_user_config_mapper(), get_ai_user_config_cache()
    )


def provide_mcp_admin_service(
    tools: Annotated[MCPServerTools, Depends(provide_mcp_tools)],
) -> McpAdminService:
    return get_mcp_admin_service(get_mcp_config_cache(), tools)


McpAdminServiceDep = Annotated[McpAdminService, Depends(provide_mcp_admin_service)]
AiUserAdminServiceDep = Annotated[
    AiUserAdminService, Depends(provide_ai_user_admin_service)
]
AiHistoryServiceDep = Annotated[AiHistoryService, Depends(provide_ai_history_service)]
AlgorithmServiceDep = Annotated[AlgorithmService, Depends(provide_algorithm_service)]
AnalyzeServiceDep = Annotated[AnalyzeService, Depends(provide_analyze_service)]
ApiLogServiceDep = Annotated[ApiLogService, Depends(provide_api_log_service)]
AiChatApplicationServiceDep = Annotated[
    AiChatApplicationService, Depends(provide_ai_chat_application_service)
]
AiChatServiceDep = Annotated[AiChatService, Depends(provide_ai_chat_service)]
GenerateServiceDep = Annotated[GenerateService, Depends(provide_generate_service)]
TagGenerateServiceDep = Annotated[
    GenerateService, Depends(provide_tag_generate_service)
]
GraphSearchServiceDep = Annotated[
    GraphSearchService, Depends(provide_graph_search_service)
]
TaskServiceDep = Annotated[TaskService, Depends(provide_task_service)]
UserServiceDep = Annotated[UserService, Depends(provide_user_service)]
VectorSearchServiceDep = Annotated[
    VectorSearchService, Depends(provide_vector_search_service)
]
