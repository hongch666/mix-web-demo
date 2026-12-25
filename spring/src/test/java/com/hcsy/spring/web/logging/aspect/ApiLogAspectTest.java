package com.hcsy.spring.web.logging.aspect;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.lang.reflect.Method;
import java.util.Map;

import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.reflect.MethodSignature;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;
import org.springframework.web.bind.annotation.RequestParam;

import com.hcsy.spring.application.service.AsyncApiLogService;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.event.ApiLogEvent;
import com.hcsy.spring.rpc.GrpcReactorContexts;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.logging.annotation.ApiLog.LogLevel;

import com.fasterxml.jackson.core.JsonParseException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;
import reactor.util.context.Context;

class ApiLogAspectTest {

    // 验证该场景的预期行为
    @Test
    @DisplayName("响应成功后发送接口日志并写入完整路径")
    void sendsLogAfterSuccess() throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        when(service.sendAsync(any(ApiLogEvent.class))).thenReturn(Mono.empty());
        ApiLogAspect aspect = new ApiLogAspect(mock(SimpleLogger.class), new ObjectMapper(), service);
        Method method = Fixture.class.getDeclaredMethod("get", Long.class);

        Mono<?> result = (Mono<?>) aspect.logAround(mockJoinPoint(method, Mono.just("ok")),
            method.getAnnotation(ApiLog.class));

        StepVerifier.create(result.contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, 1L,
            UserContext.CONTEXT_KEY_USERNAME, "u")))
            .expectNextMatches("ok"::equals).verifyComplete();

        ArgumentCaptor<ApiLogEvent> captor = ArgumentCaptor.forClass(ApiLogEvent.class);
        verify(service).sendAsync(captor.capture());
        ApiLogEvent event = captor.getValue();
        assertEquals("/fixture/item/{id}", event.getApiPath());
        assertEquals("GET", event.getApiMethod());
        assertEquals(1L, event.getUserId());
    }

    // 验证该场景的预期行为
    @Test
    @DisplayName("类路径与方法路径之间缺少分隔符时补齐斜杠")
    void joinsPathWithSeparator() throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        when(service.sendAsync(any(ApiLogEvent.class))).thenReturn(Mono.empty());
        ApiLogAspect aspect = new ApiLogAspect(mock(SimpleLogger.class), new ObjectMapper(), service);
        Method method = Fixture.class.getDeclaredMethod("list", Long.class);

        Mono<?> result = (Mono<?>) aspect.logAround(mockJoinPoint(method, Mono.just("ok")),
            method.getAnnotation(ApiLog.class));

        StepVerifier.create(result.contextWrite(Context.empty()))
            .expectNextMatches("ok"::equals).verifyComplete();

        ArgumentCaptor<ApiLogEvent> captor = ArgumentCaptor.forClass(ApiLogEvent.class);
        verify(service).sendAsync(captor.capture());
        assertEquals("/fixture/list/{id}", captor.getValue().getApiPath());
    }

    // 验证该场景的预期行为
    @Test
    @DisplayName("业务异常时同样发送接口日志")
    void sendsLogAfterError() throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        when(service.sendAsync(any(ApiLogEvent.class))).thenReturn(Mono.empty());
        ApiLogAspect aspect = new ApiLogAspect(mock(SimpleLogger.class), new ObjectMapper(), service);
        Method method = Fixture.class.getDeclaredMethod("get", Long.class);

        Mono<?> result = (Mono<?>) aspect.logAround(mockJoinPoint(method, Mono.error(new IllegalStateException("失败"))),
            method.getAnnotation(ApiLog.class));

        StepVerifier.create(result.contextWrite(Context.empty()))
            .expectError(IllegalStateException.class).verify();
        verify(service).sendAsync(any(ApiLogEvent.class));
    }

    // 注解声明 skipMq 时只保留本地日志，不再投递接口日志队列
    @Test
    @DisplayName("skipMq 为 true 时不投递接口日志队列")
    void skipsQueueWhenSkipMqEnabled() throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        ApiLogAspect aspect = new ApiLogAspect(mock(SimpleLogger.class), new ObjectMapper(), service);
        Method method = Fixture.class.getDeclaredMethod("skipped", Long.class);

        Mono<?> result = (Mono<?>) aspect.logAround(mockJoinPoint(method, Mono.just("ok")),
            method.getAnnotation(ApiLog.class));

        StepVerifier.create(result.contextWrite(Context.empty()))
            .expectNextMatches("ok"::equals).verifyComplete();
        verify(service, never()).sendAsync(any(ApiLogEvent.class));
    }

    private ProceedingJoinPoint mockJoinPoint(Method method, Mono<?> upstream) throws Throwable {
        ProceedingJoinPoint point = mock(ProceedingJoinPoint.class);
        MethodSignature signature = mock(MethodSignature.class);
        when(point.getSignature()).thenReturn(signature);
        when(signature.getMethod()).thenReturn(method);
        when(point.getArgs()).thenReturn(new Object[] { 7L });
        when(point.proceed()).thenReturn(upstream);
        return point;
    }

    @RequestMapping("/fixture")
    static class Fixture {

        @GetMapping("/item/{id}")
        @ApiLog("读取项目")
        Mono<String> get(Long id) {
            return Mono.just("ok");
        }

        @GetMapping("list/{id}")
        @ApiLog("读取列表")
        Mono<String> list(Long id) {
            return Mono.just("ok");
        }

        @GetMapping("skipped/{id}")
        @ApiLog(value = "内部读取项目", skipMq = true)
        Mono<String> skipped(Long id) {
            return Mono.just("ok");
        }
    }

    @Test
    @DisplayName("非GET请求序列化请求体并剔除敏感字段")
    void logsPostBodyAndStripsExcludedFields() throws Throwable {
        Method method = MethodFixture.class.getDeclaredMethod("post", Payload.class);
        ApiLogEvent event = runAndCapture(method, new Payload());

        assertEquals("/api/create", event.getApiPath());
        assertEquals("POST", event.getApiMethod());
        assertEquals("创建", event.getApiDescription());
        assertEquals(1L, event.getUserId());
        assertEquals("u", event.getUsername());
        assertEquals(null, event.getPathParams());
        JsonNode body = (JsonNode) event.getRequestBody();
        assertTrue(body.has("username"));
        assertFalse(body.has("password"));
    }

    @Test
    @DisplayName("覆盖各种HTTP方法、路径拼接与日志级别")
    void logsAllHttpMethodsAndPathCombinations() throws Throwable {
        ApiLogEvent put = runAndCapture(MethodFixture.class.getDeclaredMethod("put", Payload.class),
            new Payload());
        assertEquals("PUT", put.getApiMethod());
        assertEquals("/api/update", put.getApiPath());

        ApiLogEvent delete = runAndCapture(MethodFixture.class.getDeclaredMethod("delete", Long.class), 5L);
        assertEquals("DELETE", delete.getApiMethod());
        assertEquals("/api/remove/{id}", delete.getApiPath());
        assertEquals(Map.of("id", 5L), delete.getPathParams());

        ApiLogEvent patch = runAndCapture(MethodFixture.class.getDeclaredMethod("patch", Payload.class),
            new Payload());
        assertEquals("PATCH", patch.getApiMethod());
        assertEquals("/api/patch", patch.getApiPath());
        assertEquals(null, patch.getRequestBody());

        ApiLogEvent raw = runAndCapture(MethodFixture.class.getDeclaredMethod("raw"));
        assertEquals("POST", raw.getApiMethod());
        assertEquals("/api/raw", raw.getApiPath());

        ApiLogEvent noMethod = runAndCapture(MethodFixture.class.getDeclaredMethod("noMethod"));
        assertEquals(Messages.UNKNOWN_HTTP_METHOD, noMethod.getApiMethod());
        assertEquals("/api/no-method", noMethod.getApiPath());

        ApiLogEvent relative = runAndCapture(MethodFixture.class.getDeclaredMethod("relative"));
        assertEquals("GET", relative.getApiMethod());
        assertEquals("/api/relative", relative.getApiPath());
        assertEquals(null, relative.getRequestBody());

        ApiLogEvent emptyPath = runAndCapture(MethodFixture.class.getDeclaredMethod("emptyPath"));
        assertEquals("/api", emptyPath.getApiPath());

        ApiLogEvent unmapped = runAndCapture(MethodFixture.class.getDeclaredMethod("unmapped"));
        assertEquals(Messages.UNKNOWN_HTTP_METHOD, unmapped.getApiMethod());
        assertEquals("/api", unmapped.getApiPath());

        ApiLogEvent plain = runAndCapture(PlainFixture.class.getDeclaredMethod("plainRelative"));
        assertEquals("/plain-relative", plain.getApiPath());

        ApiLogEvent trailing = runAndCapture(TrailingFixture.class.getDeclaredMethod("child"));
        assertEquals("/trailing/child", trailing.getApiPath());
    }

    @Test
    @DisplayName("提取路径、查询、请求体与基础类型参数并记录起始日志")
    void extractsAnnotatedAndTypedParameters() throws Throwable {
        Method method = MethodFixture.class.getDeclaredMethod("params", Long.class, Long.class, String.class,
            String.class, String.class, Payload.class, Integer.class, int.class, String.class, Payload.class);
        Payload payload = new Payload();
        ApiLogEvent event = runAndCapture(method, 1L, 2L, "qp", "qv", "qn", payload, 5, 6, "text", payload);
        assertEquals("/api/params/{pathExplicit}/{other}", event.getApiPath());
        assertEquals(Map.of("pathExplicit", 1L, "other", 2L), event.getPathParams());
        assertTrue(((JsonNode) event.getRequestBody()).has("username"));

        ApiLogEvent nullBody = runAndCapture(method, 1L, 2L, "qp", "qv", "qn", null, 5, 6, "text", payload);
        assertEquals(null, nullBody.getRequestBody());

        Method typed = MethodFixture.class.getDeclaredMethod("typedParams", int.class, boolean.class,
            Boolean.class, byte.class, char.class, Character.class, short.class, Short.class, Integer.class,
            Long.class, Float.class, Double.class, Payload.class);
        ApiLogEvent typedEvent = runAndCapture(typed, 1, true, true, (byte) 2, 'c', 'd', (short) 3,
            (short) 4, 5, 6L, 1.5F, 2.5D, payload);
        assertEquals("/api/typed", typedEvent.getApiPath());

        ApiLogEvent emptyPathVar = runAndCapture(
            MethodFixture.class.getDeclaredMethod("emptyPathVar", String.class), "value");
        assertEquals(1, emptyPathVar.getPathParams().size());
    }

    @Test
    @DisplayName("序列化参数失败时降级为类名并记录错误日志")
    void fallsBackWhenParameterSerializationFails() throws Throwable {
        ObjectMapper failingMapper = mock(ObjectMapper.class);
        when(failingMapper.valueToTree(any())).thenReturn(new ObjectNode(JsonNodeFactory.instance));
        when(failingMapper.writeValueAsString(any()))
            .thenThrow(new JsonParseException(null, "failed"));
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        when(service.sendAsync(any(ApiLogEvent.class))).thenReturn(Mono.empty());
        SimpleLogger logger = mock(SimpleLogger.class);
        ApiLogAspect aspect = new ApiLogAspect(logger, failingMapper, service);
        Method method = MethodFixture.class.getDeclaredMethod("jsonError", Payload.class);

        Mono<?> result = (Mono<?>) aspect.logAround(mockJoinPointWithArgs(method, Mono.just("ok"),
            new Payload()), method.getAnnotation(ApiLog.class));
        StepVerifier.create(result.contextWrite(Context.empty()))
            .expectNextMatches("ok"::equals)
            .verifyComplete();

        verify(service).sendAsync(any(ApiLogEvent.class));
        verify(logger).error(anyString(), any(JsonParseException.class));
    }

    @Test
    @DisplayName("非响应式返回值原样返回且空Mono成功也投递日志")
    void handlesNonMonoResultAndEmptyMono() throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        ApiLogAspect aspect = new ApiLogAspect(mock(SimpleLogger.class), new ObjectMapper(), service);
        Method method = MethodFixture.class.getDeclaredMethod("nonMono");
        ProceedingJoinPoint nonMonoPoint = mock(ProceedingJoinPoint.class);
        MethodSignature nonMonoSignature = mock(MethodSignature.class);
        when(nonMonoPoint.getSignature()).thenReturn(nonMonoSignature);
        when(nonMonoSignature.getMethod()).thenReturn(method);
        when(nonMonoPoint.proceed()).thenReturn("raw");
        Object result = aspect.logAround(nonMonoPoint, method.getAnnotation(ApiLog.class));
        assertEquals("raw", result);
        verify(service, never()).sendAsync(any(ApiLogEvent.class));

        when(service.sendAsync(any(ApiLogEvent.class))).thenReturn(Mono.empty());
        Method getMethod = Fixture.class.getDeclaredMethod("get", Long.class);
        Mono<?> empty = (Mono<?>) aspect.logAround(mockJoinPoint(getMethod, Mono.empty()),
            getMethod.getAnnotation(ApiLog.class));
        StepVerifier.create(empty.contextWrite(Context.empty())).verifyComplete();
        ArgumentCaptor<ApiLogEvent> captor = ArgumentCaptor.forClass(ApiLogEvent.class);
        verify(service).sendAsync(captor.capture());
        assertEquals(0L, captor.getValue().getUserId());
        assertEquals(Messages.UNKNOWN_USERNAME, captor.getValue().getUsername());
    }

    private ApiLogEvent runAndCapture(Method method, Object... args) throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        when(service.sendAsync(any(ApiLogEvent.class))).thenReturn(Mono.empty());
        ApiLogAspect aspect = new ApiLogAspect(mock(SimpleLogger.class), new ObjectMapper(), service);
        Mono<?> result = (Mono<?>) aspect.logAround(mockJoinPointWithArgs(method, Mono.just("ok"), args),
            method.getAnnotation(ApiLog.class));
        StepVerifier.create(result.contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, 1L,
            UserContext.CONTEXT_KEY_USERNAME, "u"))).expectNextMatches("ok"::equals).verifyComplete();
        ArgumentCaptor<ApiLogEvent> captor = ArgumentCaptor.forClass(ApiLogEvent.class);
        verify(service).sendAsync(captor.capture());
        return captor.getValue();
    }

    private ProceedingJoinPoint mockJoinPointWithArgs(Method method, Mono<?> upstream, Object... args)
        throws Throwable {
        ProceedingJoinPoint point = mock(ProceedingJoinPoint.class);
        MethodSignature signature = mock(MethodSignature.class);
        when(point.getSignature()).thenReturn(signature);
        when(signature.getMethod()).thenReturn(method);
        when(point.getArgs()).thenReturn(args);
        when(point.proceed()).thenReturn(upstream);
        return point;
    }

    static class Payload {
        private final String username = "alice";
        private final String password = "secret";

        public String getUsername() {
            return username;
        }

        public String getPassword() {
            return password;
        }
    }

    @RequestMapping("/api")
    static class MethodFixture {
        @PostMapping("/create")
        @ApiLog(value = "创建", excludeFields = { "password" })
        Mono<String> post(@RequestBody Payload body) {
            return Mono.just("ok");
        }

        @PutMapping("/update")
        @ApiLog("更新")
        Mono<String> put(@RequestBody Payload body) {
            return Mono.just("ok");
        }

        @DeleteMapping("/remove/{id}")
        @ApiLog("删除")
        Mono<String> delete(@PathVariable("id") Long id) {
            return Mono.just("ok");
        }

        @PatchMapping("/patch")
        @ApiLog(value = "补丁", includeParams = false, level = LogLevel.WARN)
        Mono<String> patch(Payload payload) {
            return Mono.just("ok");
        }

        @RequestMapping(value = "/raw", method = RequestMethod.POST)
        @ApiLog(value = "原始", includeParams = false, level = LogLevel.ERROR)
        Mono<String> raw() {
            return Mono.just("ok");
        }

        @RequestMapping("/no-method")
        @ApiLog("无方法")
        Mono<String> noMethod() {
            return Mono.just("ok");
        }

        @GetMapping("relative")
        @ApiLog("相对")
        Mono<String> relative() {
            return Mono.just("ok");
        }

        @GetMapping
        @ApiLog("空路径")
        Mono<String> emptyPath() {
            return Mono.just("ok");
        }

        @ApiLog("未知方法")
        Mono<String> unmapped() {
            return Mono.just("ok");
        }

        @PostMapping("/params/{pathExplicit}/{other}")
        @ApiLog(value = "参数测试", excludeFields = { "password" })
        Mono<String> params(@PathVariable("pathExplicit") Long explicitPath, @PathVariable Long other,
            @RequestParam String queryPlain, @RequestParam("query_value") String queryValue,
            @RequestParam(name = "query_named") String queryNamed, @RequestBody Payload body, Integer count,
            int primitive, String text, Payload plain) {
            return Mono.just("ok");
        }

        @GetMapping("/typed")
        @ApiLog(value = "类型测试", includeParams = true)
        Mono<String> typedParams(int pInt, boolean pBool, Boolean wBool, byte wByte, char pChar,
            Character wChar, short wShort, Short wShortObj, Integer wInt, Long wLong, Float wFloat, Double wDouble,
            Payload obj) {
            return Mono.just("ok");
        }

        @DeleteMapping("/empty-path/{ignored}")
        @ApiLog("空路径变量")
        Mono<String> emptyPathVar(@PathVariable String ignored) {
            return Mono.just("ok");
        }

        @GetMapping("/json-error")
        @ApiLog(value = "序列化失败", includeParams = true)
        Mono<String> jsonError(Payload payload) {
            return Mono.just("ok");
        }

        @GetMapping("/non-mono")
        @ApiLog("非响应式")
        String nonMono() {
            return "raw";
        }
    }

    static class PlainFixture {
        @GetMapping("plain-relative")
        @ApiLog("无类路径")
        Mono<String> plainRelative() {
            return Mono.just("ok");
        }
    }

    @RequestMapping("/trailing/")
    static class TrailingFixture {
        @GetMapping("child")
        @ApiLog("尾斜杠")
        Mono<String> child() {
            return Mono.just("ok");
        }
    }

    @Test
    @DisplayName("gRPC RPC 调用上下文跳过 HTTP 起始与耗时日志且不投递队列")
    void skipsHttpLogsAndQueueWhenGrpcCallMarkerPresent() throws Throwable {
        AsyncApiLogService service = mock(AsyncApiLogService.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        ApiLogAspect aspect = new ApiLogAspect(logger, new ObjectMapper(), service);
        Method method = Fixture.class.getDeclaredMethod("get", Long.class);

        Mono<?> success = (Mono<?>) aspect.logAround(mockJoinPoint(method, Mono.just("ok")),
            method.getAnnotation(ApiLog.class));
        StepVerifier.create(success.contextWrite(ctx -> ctx.put(GrpcReactorContexts.GRPC_CALL_KEY, Boolean.TRUE)))
            .expectNextCount(1).verifyComplete();

        Mono<?> failure = (Mono<?>) aspect.logAround(
            mockJoinPoint(method, Mono.error(new IllegalStateException("grpc-fail"))),
            method.getAnnotation(ApiLog.class));
        StepVerifier.create(failure.contextWrite(ctx -> ctx.put(GrpcReactorContexts.GRPC_CALL_KEY, Boolean.TRUE)))
            .expectError(IllegalStateException.class).verify();

        verify(service, never()).sendAsync(any(ApiLogEvent.class));
        verify(logger, never()).info(anyString());
        verify(logger, never()).error(anyString());
    }
}
