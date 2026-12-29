import asyncio
import time
from typing import Any, Optional

import httpx
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.core.auth import InternalTokenUtil
from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import HeaderNames, HttpCode, Messages
from app.core.errors import BusinessException
from app.core.middleware import (
    get_current_session_id,
    get_current_token,
    get_current_user_id,
    get_current_username,
)
from app.core.telemetry.metrics import client_duration, client_requests

from .nacos import get_service_instance

# 共享 httpx 客户端实例（由 lifespan 初始化，供外部资源抓取复用连接池）
_shared_http_client: Optional[httpx.AsyncClient] = None

# 内网服务调用专用的 httpx 客户端实例（由 lifespan 初始化）
# 必须设置 trust_env=False：容器运行时 Docker CLI 会把宿主代理注入 HTTP(S)_PROXY，
# 而 httpx 对 no_proxy 的 CIDR 写法（如 172.16.0.0/12）不识别，会导致按实例 IP
# 发起的内网请求被转发到宿主代理并返回 502
_internal_http_client: Optional[httpx.AsyncClient] = None

# 远程调用配置（从 application.yaml 加载）
_remote_call_config: Optional[dict[str, Any]] = None


def _get_remote_call_config() -> dict[str, Any]:
    """获取远程调用配置"""
    global _remote_call_config
    if _remote_call_config is None:
        loaded: dict[str, Any] = load_config("remote_call")
        _remote_call_config = loaded
        return loaded
    return _remote_call_config


def set_shared_http_client(client: httpx.AsyncClient) -> None:
    """由 lifespan 设置共享的 httpx 客户端"""
    global _shared_http_client
    _shared_http_client = client


def get_shared_http_client() -> Optional[httpx.AsyncClient]:
    """获取共享的 httpx 客户端"""
    return _shared_http_client


def set_internal_http_client(client: httpx.AsyncClient) -> None:
    """由 lifespan 设置内网服务调用使用的 httpx 客户端"""
    global _internal_http_client
    _internal_http_client = client


def get_internal_http_client() -> Optional[httpx.AsyncClient]:
    """获取内网服务调用使用的 httpx 客户端"""
    return _internal_http_client


class CircuitBreakerOpenError(Exception):
    """熔断器处于打开状态"""


class SimpleCircuitBreaker:
    """轻量级熔断器，避免下游持续故障时请求雪崩"""

    def __init__(
        self,
        failure_threshold: Optional[int] = None,
        recovery_timeout: Optional[float] = None,
    ) -> None:
        """初始化熔断器的失败阈值与恢复时长（缺省取远程调用配置），并将失败计数与熔断截止时间清零"""
        config = _get_remote_call_config()
        cb_config = config.get("circuit_breaker", {})
        self.failure_threshold: int = failure_threshold or cb_config.get(
            "failure_threshold"
        )
        self.recovery_timeout: float = recovery_timeout or cb_config.get(
            "recovery_timeout"
        )
        self.failure_count: int = 0
        self.open_until: float = 0.0

    def allow_request(self) -> None:
        """熔断器处于打开状态且未到恢复时间时抛出异常拦截请求，否则放行"""
        now: float = time.monotonic()
        if self.open_until > now:
            raise CircuitBreakerOpenError(Messages.CIRCUIT_BREAKER_OPEN)

    def record_success(self) -> None:
        """调用成功后清零失败计数并解除熔断状态"""
        self.failure_count = 0
        self.open_until = 0.0

    def record_failure(self) -> None:
        """累计失败次数，达到阈值后按恢复时长打开熔断器"""
        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self.open_until = time.monotonic() + self.recovery_timeout


_SERVICE_BREAKERS: dict[str, SimpleCircuitBreaker] = {}


def _get_service_breaker(service_name: str) -> SimpleCircuitBreaker:
    """按服务名获取对应的熔断器实例，不存在时创建并缓存"""
    breaker: Optional[SimpleCircuitBreaker] = _SERVICE_BREAKERS.get(service_name)
    if breaker is None:
        breaker = SimpleCircuitBreaker()
        _SERVICE_BREAKERS[service_name] = breaker
    return breaker


def _build_default_headers() -> dict[str, str]:
    """构建基础用户上下文请求头"""
    user_id: Optional[int] = get_current_user_id()
    username: str = get_current_username() or ""
    session_id: str = get_current_session_id() or ""
    token: Optional[str] = get_current_token()
    headers: dict[str, str] = {
        HeaderNames.USER_ID: str(user_id) if user_id is not None else "",
        HeaderNames.USERNAME: username,
        HeaderNames.SESSION_ID: session_id,
    }
    if token:
        headers[HeaderNames.AUTHORIZATION] = f"{HeaderNames.BEARER_PREFIX}{token}"
    return headers


def _build_internal_token_header(user_id: str) -> dict[str, str]:
    """构建内部服务令牌请求头"""
    try:
        internal_token_util: InternalTokenUtil = InternalTokenUtil()
        user_id_num: int = int(user_id) if user_id else -1
        final_user_id: int = user_id_num if user_id_num > 0 else -1
        service_config: dict[str, Any] = load_config("nacos")
        service_name_config: str = service_config["service_name"]
        internal_token: str = internal_token_util.generate_internal_token(
            final_user_id, service_name_config
        )
        token_header: str = f"{HeaderNames.BEARER_PREFIX}{internal_token}"
        return {HeaderNames.INTERNAL_TOKEN: token_header}
    except Exception as e:
        Logger.error(Messages.INTERNAL_TOKEN_GENERATION_FAILED(e))
        return {}


def _merge_headers(headers: Optional[dict[str, str]]) -> dict[str, str]:
    """合并默认请求头与调用方自定义请求头"""
    default_headers: dict[str, str] = _build_default_headers()
    default_headers.update(
        _build_internal_token_header(default_headers[HeaderNames.USER_ID])
    )
    merged_headers: dict[str, str] = {**default_headers, **(headers or {})}
    return merged_headers


async def _resolve_service_url(
    service_name: str,
    path: str,
    excluded_endpoints: Optional[set[str]] = None,
) -> str:
    """通过服务发现生成远程调用 URL，可传入本次调用已尝试的 ip:port 排除集合

    Nacos SDK 的实例查询为同步 HTTP 调用，使用 to_thread 放入线程池执行，
    避免在重试循环中反复阻塞事件循环
    """
    if excluded_endpoints is None:
        instance: dict[str, Any] = await asyncio.to_thread(
            get_service_instance, service_name
        )
    else:
        instance = await asyncio.to_thread(
            get_service_instance, service_name, excluded_endpoints
        )
    return f"http://{instance['ip']}:{instance['port']}{path}"


def _should_retry_remote_call(error: BaseException) -> bool:
    """仅对瞬时性错误重试，避免无意义放大故障"""
    if isinstance(error, httpx.RequestError):
        return True
    if isinstance(error, httpx.HTTPStatusError):
        return (
            error.response.status_code >= HttpCode.INTERNAL_SERVER_ERROR
            or error.response.status_code == HttpCode.TOO_MANY_REQUESTS
        )
    return False


def _is_breaker_failure(error: Exception) -> bool:
    """判断异常是否计入熔断失败

    只有服务端故障、限流与网络类错误计失败；
    4xx 与业务错误码是请求侧问题，计入会因参数写错触发熔断，阻断正常请求
    """
    if isinstance(error, httpx.RequestError):
        return True
    if isinstance(error, httpx.HTTPStatusError):
        status_code: int = error.response.status_code
        return (
            status_code >= HttpCode.INTERNAL_SERVER_ERROR
            or status_code == HttpCode.TOO_MANY_REQUESTS
        )
    return False


def _before_retry_log(retry_state: RetryCallState) -> None:
    """输出 tenacity 重试日志"""
    outcome = retry_state.outcome
    error: Optional[BaseException] = (
        outcome.exception() if outcome is not None else None
    )
    Logger.warning(Messages.REMOTE_SERVICE_RETRY(retry_state.attempt_number + 1, error))


async def _request_remote_service(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    headers: dict[str, str],
    params: Optional[dict[str, Any]],
    data: Optional[dict[str, Any]],
    json: Optional[dict[str, Any]],
    timeout: float | httpx.Timeout,
) -> dict[str, Any]:
    """执行一次真正的异步远程请求

    timeout 透传到 client.request，确保即使使用 lifespan 中创建的共享客户端，
    也能按配置默认超时（remote_call.timeout）或调用方显式传入的超时覆盖客户端级默认值
    """
    response: httpx.Response = await client.request(
        method=method,
        url=url,
        headers=headers,
        params=params,
        data=data,
        json=json,
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()


def _extract_remote_error_detail(response: httpx.Response) -> str:
    """提取下游统一响应体里的错误说明，便于调用方据此调整参数"""
    try:
        payload: dict[str, Any] = response.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    for key in ("msg", "message"):
        detail = payload.get(key)
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
    return ""


def _build_remote_service_error(
    service_name: str, error: Exception
) -> BusinessException:
    """统一映射远程调用错误"""
    if isinstance(error, CircuitBreakerOpenError):
        Logger.warning(Messages.REMOTE_SERVICE_CIRCUIT_OPEN(service_name))
        return BusinessException(
            Messages.REMOTE_SERVICE_DEGRADED(service_name),
            HttpCode.SERVICE_UNAVAILABLE,
            Messages.ERROR_SERVICE_CALL_FAILED,
        )
    if isinstance(error, httpx.HTTPStatusError):
        status_code: int = error.response.status_code
        detail: str = _extract_remote_error_detail(error.response)
        # 4xx 属于调用方参数问题，把下游说明透出，调用方可据此自行调整参数
        if (
            detail
            and HttpCode.BAD_REQUEST <= status_code < HttpCode.INTERNAL_SERVER_ERROR
        ):
            Logger.error(
                Messages.REMOTE_SERVICE_REJECTED(service_name, status_code, detail)
            )
            return BusinessException(
                Messages.REMOTE_SERVICE_REJECTED(service_name, status_code, detail),
                HttpCode.BAD_GATEWAY,
                Messages.ERROR_SERVICE_CALL_FAILED,
            )
        Logger.error(
            Messages.REMOTE_SERVICE_NON_SUCCESS(
                service_name, status_code, error.request.url
            )
        )
    elif isinstance(error, httpx.RequestError):
        Logger.error(Messages.REMOTE_SERVICE_NETWORK_ERROR(service_name, error))
    elif isinstance(error, ValueError):
        Logger.error(Messages.REMOTE_SERVICE_RESPONSE_PARSE_ERROR(service_name, error))
    else:
        Logger.error(Messages.REMOTE_SERVICE_CALL_ERROR(service_name, error))

    return BusinessException(
        Messages.REMOTE_SERVICE_UNAVAILABLE(service_name),
        HttpCode.BAD_GATEWAY,
        Messages.ERROR_SERVICE_CALL_FAILED,
    )


async def call_remote_service(
    service_name: str,
    path: str,
    method: str = "GET",
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, Any]] = None,
    data: Optional[dict[str, Any]] = None,
    json: Optional[dict[str, Any]] = None,
    retries: Optional[int] = None,
    timeout: Optional[float] = None,
) -> dict[str, Any]:
    """
    通过 Nacos 服务发现并调用远程服务

    优先使用 lifespan 中创建的内网专用 httpx.AsyncClient（长连接池复用，
    且 trust_env=False 不走环境代理），不可用时才创建临时客户端
    """
    # 从配置文件读取默认值
    config = _get_remote_call_config()
    if retries is None:
        retries = config.get("max_retries", 3)
    if timeout is None:
        timeout = config.get("timeout", 30.0)

    # 确保 retries 和 timeout 不为 None
    assert retries is not None
    assert timeout is not None

    merged_headers: dict[str, str] = _merge_headers(headers)
    breaker: SimpleCircuitBreaker = _get_service_breaker(service_name)

    # 优先使用内网长连接池，不可用时创建临时客户端
    internal_client: Optional[httpx.AsyncClient] = get_internal_http_client()
    if internal_client is not None:
        return await _call_with_client(
            internal_client,
            service_name,
            path,
            method,
            merged_headers,
            params,
            data,
            json,
            retries,
            breaker,
            timeout,
        )
    else:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            return await _call_with_client(
                client,
                service_name,
                path,
                method,
                merged_headers,
                params,
                data,
                json,
                retries,
                breaker,
                timeout,
            )


async def _call_with_client(
    client: httpx.AsyncClient,
    service_name: str,
    path: str,
    method: str,
    headers: dict[str, str],
    params: Optional[dict[str, Any]],
    data: Optional[dict[str, Any]],
    json: Optional[dict[str, Any]],
    retries: int,
    breaker: SimpleCircuitBreaker,
    timeout: float,
) -> dict[str, Any]:
    """使用指定客户端执行远程调用（含熔断、优先未尝试实例与瞬时错误重试）"""
    started_at: float = time.perf_counter()
    attempted_endpoints: set[str] = set()
    try:
        breaker.allow_request()
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(retries),
            wait=wait_exponential(multiplier=0.2, min=0.2, max=2),
            retry=retry_if_exception(_should_retry_remote_call),
            before_sleep=_before_retry_log,
            reraise=True,
        ):
            with attempt:
                url: str = await _resolve_service_url(
                    service_name, path, excluded_endpoints=attempted_endpoints
                )
                parsed_url = httpx.URL(url)
                attempted_endpoints.add(f"{parsed_url.host}:{parsed_url.port}")
                Logger.info(
                    Messages.REMOTE_SERVICE_REQUEST(
                        service_name, method, url, attempt.retry_state.attempt_number
                    )
                )
                result: Any = await _request_remote_service(
                    client=client,
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    data=data,
                    json=json,
                    timeout=timeout,
                )
                # 校验业务响应码
                if isinstance(result, dict) and result.get("code") != HttpCode.OK:
                    error_msg: str = result.get("msg", Messages.UNKNOWN_ERROR)
                    Logger.error(
                        Messages.REMOTE_SERVICE_BUSINESS_ERROR(
                            service_name, result.get("code"), error_msg
                        )
                    )
                    raise BusinessException(
                        Messages.REMOTE_SERVICE_CALL_FAILED(service_name, error_msg),
                        HttpCode.BAD_GATEWAY,
                        Messages.ERROR_SERVICE_CALL_FAILED,
                    )
                breaker.record_success()
                client_requests.labels(service_name, method.upper(), "success").inc()
                client_duration.labels(service_name, method.upper()).observe(
                    time.perf_counter() - started_at
                )
                return result
    except Exception as e:
        client_requests.labels(service_name, method.upper(), "failure").inc()
        client_duration.labels(service_name, method.upper()).observe(
            time.perf_counter() - started_at
        )
        if _is_breaker_failure(e):
            breaker.record_failure()
        if isinstance(e, BusinessException):
            raise
        raise _build_remote_service_error(service_name, e) from e

    raise BusinessException(
        Messages.REMOTE_SERVICE_UNAVAILABLE(service_name),
        HttpCode.BAD_GATEWAY,
        Messages.ERROR_SERVICE_CALL_FAILED,
    )
