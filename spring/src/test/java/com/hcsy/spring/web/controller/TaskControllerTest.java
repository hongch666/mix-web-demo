package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.when;

import java.util.concurrent.atomic.AtomicInteger;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.application.service.TaskService;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.web.security.aspect.RequirePermissionAspect;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = TaskController.class)
@Import({ JacksonConfig.class, RequirePermissionAspect.class })
class TaskControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private TaskService taskService;

    @MockBean
    private PermissionChecker permissionChecker;

    @MockBean
    private SimpleLogger simpleLogger;

    private final AtomicInteger sideEffects = new AtomicInteger();

    @BeforeEach
    void setUpTaskServiceMonoStubs() {
        sideEffects.set(0);
        Mono<Void> deferred = Mono.defer(() -> {
            sideEffects.incrementAndGet();
            return Mono.empty();
        });
        when(taskService.triggerTokenCleanup()).thenReturn(deferred);
        when(taskService.triggerNotificationOutbox()).thenReturn(deferred);
        when(taskService.triggerSyncOutbox()).thenReturn(deferred);
    }

    @Test
    @DisplayName("手动任务接口：管理员携带网关头可触发并立即返回成功")
    void adminWithGatewayHeadersCanTrigger() {
        when(permissionChecker.hasAnyRole(anyLong(), any(String[].class))).thenReturn(Mono.just(true));

        client.post().uri("/task/clean")
            .header(HeaderNames.USER_ID, "7")
            .header("Authorization", "Bearer user-jwt")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").isEqualTo(200);

        assertThat(sideEffects.get()).isEqualTo(1);
    }

    @ParameterizedTest
    @ValueSource(strings = { "/task/clean", "/task/notification-outbox", "/task/sync-outbox" })
    @DisplayName("手动任务接口：未携带网关注入用户头时返回 403 且不执行任务")
    void unauthenticatedWithoutGatewayUserReturnsForbidden(String uri) {
        client.post().uri(uri).exchange().expectStatus().isForbidden();

        assertThat(sideEffects.get()).isZero();
    }

    @Test
    @DisplayName("手动任务接口：非管理员登录用户返回 403 且不执行任务")
    void nonAdminUserReturnsForbidden() {
        when(permissionChecker.hasAnyRole(anyLong(), any(String[].class))).thenReturn(Mono.just(false));

        client.post().uri("/task/clean")
            .header(HeaderNames.USER_ID, "8")
            .exchange()
            .expectStatus().isForbidden();

        assertThat(sideEffects.get()).isZero();
    }

    @Test
    @DisplayName("手动任务接口：锁繁忙时透传 HTTP 429 与繁忙提示")
    void manualTaskReturnsHttp429WhenLockBusy() {
        when(permissionChecker.hasAnyRole(anyLong(), any(String[].class))).thenReturn(Mono.just(true));
        when(taskService.triggerTokenCleanup()).thenReturn(Mono.error(BusinessException.builder()
            .httpStatus(HttpCode.TOO_MANY_REQUESTS).errorMessage(Messages.LOCK_BUSY).build()));

        client.post().uri("/task/clean")
            .header(HeaderNames.USER_ID, "7")
            .header("Authorization", "Bearer user-jwt")
            .exchange()
            .expectStatus().isEqualTo(HttpCode.TOO_MANY_REQUESTS)
            .expectBody()
            .jsonPath("$.code").isEqualTo(HttpCode.TOO_MANY_REQUESTS)
            .jsonPath("$.msg").isEqualTo(Messages.LOCK_BUSY);
    }
}
