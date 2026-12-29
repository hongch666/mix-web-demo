package com.hcsy.spring.web.security.aspect;

import java.lang.annotation.Annotation;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.List;

import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.aspectj.lang.reflect.MethodSignature;
import org.springframework.core.DefaultParameterNameDiscoverer;
import org.springframework.core.ParameterNameDiscoverer;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;

import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.SyncEventCollector;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.web.security.annotation.RequirePermission;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.core.publisher.Signal;
import reactor.util.function.Tuple2;
import reactor.util.function.Tuples;

/**
 * 权限校验切面
 * 只负责从切点提取目标资源标识与编排校验顺序，角色读取和归属判定由 PermissionChecker 承担
 */
@Aspect
@Component
@Order(20)
@RequiredArgsConstructor
public class RequirePermissionAspect {

    private final PermissionChecker permissionChecker;
    private final SimpleLogger logger;
    private final ParameterNameDiscoverer parameterNameDiscoverer = new DefaultParameterNameDiscoverer();

    /**
     * 环绕通知，对标注 @RequirePermission 的接口先校验资源是否已公开，再校验登录与角色，角色不匹配时按注解配置校验资源归属，未通过则抛出403业务异常
     */
    @Around("@annotation(requirePermission)")
    public Object checkPermission(ProceedingJoinPoint joinPoint, RequirePermission requirePermission)
        throws Throwable {
        Object result = joinPoint.proceed();
        if (!(result instanceof Mono<?> businessMono)) {
            return result;
        }
        return Mono.deferContextual(context -> {
            Long currentUserId = UserContext.getUserId(context);
            if (currentUserId != null && requirePermission.allowPublished()) {
                return allowPublished(joinPoint, requirePermission, currentUserId, businessMono);
            }
            return isPublishedReadable(joinPoint, requirePermission)
                .flatMap(publishedReadable -> {
                    if (Boolean.TRUE.equals(publishedReadable)) {
                        logger.info(Messages.PUBLIC_RESOURCE_PASS);
                        return businessMono;
                    }
                    if (currentUserId == null) {
                        logger.info(Messages.UNLOGIN_DEFAULT);
                        return Mono.error(forbidden());
                    }
                    return authorize(joinPoint, requirePermission, currentUserId).then(businessMono);
                });
        });
    }

    /**
     * 并行发起公开性与角色校验并将双方结果物化为值：公开可读为 true 时立即放行并取消角色订阅，公开不可读时再按角色结果鉴权
     */
    private <T> Mono<T> allowPublished(ProceedingJoinPoint joinPoint, RequirePermission permission,
        Long currentUserId, Mono<T> businessMono) {
        Mono<Tuple2<Boolean, Signal<Boolean>>> publishedCheck = isPublishedReadable(joinPoint, permission)
            .materialize()
            .map(signal -> Tuples.of(Boolean.TRUE, signal));
        Mono<Tuple2<Boolean, Signal<Boolean>>> roleCheck = permissionChecker
            .hasAnyRole(currentUserId, permission.roles())
            .materialize()
            .map(signal -> Tuples.of(Boolean.FALSE, signal));
        return Flux.merge(publishedCheck, roleCheck)
            .takeUntil(check -> Boolean.TRUE.equals(check.getT1())
                && (check.getT2().isOnError() || Boolean.TRUE.equals(check.getT2().get())))
            .collectList()
            .flatMap(checks -> {
                Signal<Boolean> publishedSignal = firstSignalOf(checks, true);
                if (publishedSignal == null) {
                    return Mono.error(forbidden());
                }
                if (publishedSignal.isOnError()) {
                    return Mono.error(publishedSignal.getThrowable());
                }
                if (Boolean.TRUE.equals(publishedSignal.get())) {
                    logger.info(Messages.PUBLIC_RESOURCE_PASS);
                    return businessMono;
                }
                Signal<Boolean> roleSignal = firstSignalOf(checks, false);
                if (roleSignal != null && roleSignal.isOnError()) {
                    return Mono.error(roleSignal.getThrowable());
                }
                boolean roleAllowed = roleSignal != null && Boolean.TRUE.equals(roleSignal.get());
                return authorizeWithRole(joinPoint, permission, currentUserId, roleAllowed).then(businessMono);
            });
    }

    /**
     * 按来源标记取出首个物化结果信号
     */
    private Signal<Boolean> firstSignalOf(List<Tuple2<Boolean, Signal<Boolean>>> checks, boolean published) {
        return checks.stream()
            .filter(check -> published == Boolean.TRUE.equals(check.getT1()))
            .map(Tuple2::getT2)
            .findFirst()
            .orElse(null);
    }

    /**
     * 角色校验先于归属校验，角色不匹配且不允许操作自身数据时直接拒绝
     */
    private Mono<Void> authorize(ProceedingJoinPoint joinPoint, RequirePermission permission, Long currentUserId) {
        return permissionChecker.hasAnyRole(currentUserId, permission.roles())
            .flatMap(roleAllowed -> authorizeWithRole(joinPoint, permission, currentUserId, roleAllowed));
    }

    /**
     * 按已解析的角色结果继续判定放行或归属，保持角色校验先于归属校验的短路语义
     */
    private Mono<Void> authorizeWithRole(ProceedingJoinPoint joinPoint, RequirePermission permission,
        Long currentUserId, boolean roleAllowed) {
        if (roleAllowed) {
            logger.info(Messages.ADMIN_PASS);
            return Mono.empty();
        }
        if (!permission.allowSelf()) {
            return Mono.error(forbidden());
        }
        return checkOwnership(joinPoint, permission, currentUserId)
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(forbidden()))
            .then();
    }

    /**
     * 注解声明 allowPublished 时解析目标资源并判断是否已对外公开，公开资源跳过登录与角色校验
     */
    private Mono<Boolean> isPublishedReadable(ProceedingJoinPoint joinPoint, RequirePermission permission) {
        if (!permission.allowPublished()) {
            return Mono.just(false);
        }
        return resolveTargetId(joinPoint, permission)
            .flatMap(targetId -> permissionChecker.isPubliclyReadable(targetId, permission.businessType()))
            .defaultIfEmpty(false);
    }

    /**
     * 按注解声明的参数来源解析单个目标资源标识，批量或解析失败时返回空
     */
    private Mono<Long> resolveTargetId(ProceedingJoinPoint joinPoint, RequirePermission permission) {
        return switch (permission.paramSource()) {
            case PATH_SINGLE, PATH_MULTI ->
                Mono.justOrEmpty(toLong(getPathParameter(joinPoint, permission.paramName())));
            case BODY -> resolveTargetFromBody(joinPoint, permission.paramName());
            case QUERY -> Mono.justOrEmpty(toLong(getQueryParameter(joinPoint, permission.paramName())));
        };
    }

    /**
     * 按注解声明的参数来源解析目标资源并校验归属
     */
    private Mono<Boolean> checkOwnership(ProceedingJoinPoint joinPoint, RequirePermission permission,
        Long currentUserId) {
        BusinessType businessType = permission.businessType();
        String parameterName = permission.paramName();
        return switch (permission.paramSource()) {
            case PATH_SINGLE, PATH_MULTI -> checkPathOwnership(joinPoint, permission, currentUserId, parameterName);
            case BODY -> resolveTargetFromBody(joinPoint, parameterName)
                .flatMap(targetId -> permissionChecker.isOwner(currentUserId, targetId, businessType))
                .defaultIfEmpty(false);
            case QUERY -> permissionChecker.isOwner(currentUserId,
                toLong(getQueryParameter(joinPoint, parameterName)), businessType);
        };
    }

    /**
     * 路径参数可能是单个标识，也可能是逗号分隔的批量标识
     * 批量场景先解析出唯一所有者，再与当前用户比对
     */
    private Mono<Boolean> checkPathOwnership(ProceedingJoinPoint joinPoint, RequirePermission permission,
        Long currentUserId, String parameterName) {
        Object value = getPathParameter(joinPoint, parameterName);
        if (value instanceof String text && text.contains(",")) {
            return parseIds(text)
                .flatMap(ids -> ids.isEmpty()
                    ? Mono.just(false)
                    : permissionChecker.resolveSharedOwner(ids, permission.businessType())
                        .map(owner -> currentUserId.equals(owner)))
                .defaultIfEmpty(false);
        }
        return permissionChecker.isOwner(currentUserId, toLong(value), permission.businessType());
    }

    /**
     * 将逗号分隔的ID字符串解析为去重的Long列表，解析失败时抛出400业务异常
     */
    private Mono<List<Long>> parseIds(String ids) {
        try {
            return Mono.just(Arrays.stream(ids.split(","))
                .map(String::trim)
                .filter(value -> !value.isEmpty())
                .map(Long::valueOf)
                .distinct()
                .toList());
        } catch (NumberFormatException error) {
            return Mono.error(BusinessException.builder().httpStatus(HttpCode.BAD_REQUEST)
                .errorMessage(Messages.TARGET_FAIL).cause(error).build());
        }
    }

    /**
     * 从请求体DTO中按优先级解析目标资源ID，依次读取 id 与 userId 字段，均缺失时按用户名反查用户ID
     */
    private Mono<Long> resolveTargetFromBody(ProceedingJoinPoint joinPoint, String parameterName) {
        Object body = getBody(joinPoint, parameterName);
        if (body == null) {
            return Mono.empty();
        }
        Long id = SyncEventCollector.readLong(body, "id");
        if (id != null && ("id".equals(parameterName) || parameterName.endsWith("Id"))) {
            return Mono.just(id);
        }
        Long userId = SyncEventCollector.readLong(body, "userId");
        if (userId != null) {
            return Mono.just(userId);
        }
        String username = SyncEventCollector.readString(body, "username");
        return username == null ? Mono.empty() : permissionChecker.resolveUserIdByUsername(username);
    }

    /**
     * 按注解声明的参数名从方法 @RequestParam 实参中定位查询参数值
     */
    private Object getQueryParameter(ProceedingJoinPoint joinPoint, String requestedName) {
        Method method = ((MethodSignature) joinPoint.getSignature()).getMethod();
        Object[] arguments = joinPoint.getArgs();
        Annotation[][] annotations = method.getParameterAnnotations();
        for (int index = 0; index < annotations.length; index++) {
            for (Annotation annotation : annotations[index]) {
                if (annotation instanceof RequestParam requestParam) {
                    String name = requestParam.value().isEmpty() ? requestParam.name() : requestParam.value();
                    if (name.equals(requestedName)) {
                        return arguments[index];
                    }
                }
            }
        }
        return null;
    }

    /**
     * 按注解声明的参数名从方法 @PathVariable 实参中定位路径参数值
     */
    private Object getPathParameter(ProceedingJoinPoint joinPoint, String requestedName) {
        Method method = ((MethodSignature) joinPoint.getSignature()).getMethod();
        Object[] arguments = joinPoint.getArgs();
        Annotation[][] annotations = method.getParameterAnnotations();
        for (int index = 0; index < annotations.length; index++) {
            for (Annotation annotation : annotations[index]) {
                if (annotation instanceof PathVariable pathVariable) {
                    String name = pathVariable.value().isEmpty() ? pathVariable.name() : pathVariable.value();
                    if (name.equals(requestedName) || "id".equals(requestedName)) {
                        return arguments[index];
                    }
                }
            }
        }
        return null;
    }

    /**
     * 按参数名或默认的 dto 名称从方法实参中定位请求体对象，未匹配时回退到首个参数
     */
    private Object getBody(ProceedingJoinPoint joinPoint, String requestedName) {
        String[] names = parameterNameDiscoverer.getParameterNames(
            ((MethodSignature) joinPoint.getSignature()).getMethod());
        Object[] arguments = joinPoint.getArgs();
        if (names != null) {
            for (int index = 0; index < names.length; index++) {
                if (requestedName.equals(names[index]) || "dto".equalsIgnoreCase(names[index])) {
                    return arguments[index];
                }
            }
        }
        return arguments.length == 0 ? null : arguments[0];
    }

    /**
     * 将数值或非逗号数字字符串转换为Long，无法转换时返回null
     */
    private Long toLong(Object value) {
        if (value instanceof Number number) {
            return number.longValue();
        }
        if (value instanceof String text && !text.contains(",")) {
            try {
                return Long.parseLong(text);
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }

    /**
     * 构建携带403状态码与无权限文案的业务异常
     */
    private BusinessException forbidden() {
        return BusinessException.builder().httpStatus(HttpCode.FORBIDDEN).errorMessage(Messages.NO_PERMISSION).build();
    }
}
