package com.hcsy.spring.web.controller;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.TaskService;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequirePermission;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 定时任务控制器，提供仅管理员手动触发定时任务的外部接口
 */
@RestController
@RequestMapping("/task")
@RequiredArgsConstructor
@Tag(name = "定时任务模块", description = "手动触发定时任务相关API")
public class TaskController {
    private final TaskService taskService;

    /** 管理员接口，手动触发清理过期Token任务，抢锁成功后立即返回成功，繁忙时抛出 429 */
    @PostMapping("/clean")
    @Operation(summary = "手动执行清理过期Token", description = "手动触发清理过期Token任务")
    @RequirePermission(roles = { "admin" })
    @ApiLog(value = "手动执行清理过期Token任务")
    public Mono<Result<Void>> executeTokenCleanup() {
        return taskService.triggerTokenCleanup().thenReturn(Result.success());
    }

    /** 管理员接口，手动触发通知 outbox 投递任务，抢锁成功后立即返回成功，繁忙时抛出 429 */
    @PostMapping("/notification-outbox")
    @Operation(summary = "手动执行通知 outbox 投递", description = "手动触发通知 outbox 投递任务")
    @RequirePermission(roles = { "admin" })
    @ApiLog(value = "手动执行通知 outbox 投递任务")
    public Mono<Result<Void>> executeNotificationOutbox() {
        return taskService.triggerNotificationOutbox().thenReturn(Result.success());
    }

    /** 管理员手动触发同步事件投递并立即返回 */
    @PostMapping("/sync-outbox")
    @Operation(summary = "手动执行同步 outbox 投递", description = "后台执行同步 outbox 投递与清理任务")
    @RequirePermission(roles = { "admin" })
    @ApiLog(value = "手动执行同步 outbox 投递任务")
    public Mono<Result<Void>> executeSyncOutbox() {
        return taskService.triggerSyncOutbox().thenReturn(Result.success());
    }
}
