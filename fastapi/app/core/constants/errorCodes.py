class ErrorCodes:
    """
    错误标识类 — 传给 BusinessException 的 error 参数
    """

    # ===== 401 Unauthorized =====

    ERROR_USER_NOT_LOGIN: str = "USER_NOT_LOGIN"
    """未登录"""
    ERROR_INTERNAL_TOKEN_MISSING: str = "INTERNAL_TOKEN_MISSING"
    """缺少内部服务令牌请求头"""
    ERROR_INTERNAL_TOKEN_INVALID: str = "INTERNAL_TOKEN_INVALID"
    """内部服务令牌无效"""
    ERROR_INTERNAL_TOKEN_EXPIRED: str = "INTERNAL_TOKEN_EXPIRED"
    """内部服务令牌已过期"""

    # ===== 403 Forbidden =====

    ERROR_PERMISSION_CHECK_FAILED: str = "PERMISSION_CHECK_FAILED"
    """权限校验失败"""
    ERROR_USER_NO_ADMIN_PERMISSION: str = "USER_NO_ADMIN_PERMISSION"
    """当前用户不是管理员"""
    ERROR_INTERNAL_TOKEN_SERVICE_MISMATCH: str = "INTERNAL_TOKEN_SERVICE_MISMATCH"
    """内部令牌的服务名与期望不符"""

    # ===== 404 Not Found =====

    ERROR_ARTICLE_NOT_FOUND: str = "ARTICLE_NOT_FOUND"
    """文章不存在"""
