package com.hcsy.spring.rpc.server;

import static com.hcsy.spring.rpc.GrpcPaths.path;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Function;

import org.springframework.stereotype.Component;

import com.hcsy.spring.entity.dto.SqlQueryDTO;
import com.hcsy.spring.web.controller.FocusController;
import com.hcsy.spring.web.controller.OssReferenceController;
import com.hcsy.spring.web.controller.SqlToolsController;
import com.hcsy.spring.web.controller.TaskController;
import com.hcsy.spring.web.controller.WarehouseSyncController;

import com.fasterxml.jackson.databind.JsonNode;
import reactor.core.publisher.Mono;

/**
 * 关注、OSS 引用、SQL 工具、数仓同步与定时任务共 12 个 gRPC 方法适配器
 */
@Component
public class SyncTaskRpcEndpointProvider implements GrpcEndpointProvider {

    private static final String FOCUS_SERVICE = "spring.focus.FocusInternalService";
    private static final String OSS_SERVICE = "spring.oss.OssInternalService";
    private static final String SQLTOOLS_SERVICE = "spring.sqltools.SqlToolsInternalService";
    private static final String WAREHOUSE_SERVICE = "spring.warehouse.WarehouseInternalService";
    private static final String TASK_SERVICE = "spring.task.TaskInternalService";
    private static final LocalDateTime DEFAULT_UPDATED_AFTER = LocalDateTime.of(1970, 1, 1, 0, 0);

    private final FocusController focusController;
    private final OssReferenceController ossReferenceController;
    private final SqlToolsController sqlToolsController;
    private final WarehouseSyncController warehouseSyncController;
    private final TaskController taskController;

    /** 注入关注、OSS、SQL 工具、数仓与任务 Controller 容器代理 */
    public SyncTaskRpcEndpointProvider(FocusController focusController,
        OssReferenceController ossReferenceController, SqlToolsController sqlToolsController,
        WarehouseSyncController warehouseSyncController, TaskController taskController) {
        this.focusController = focusController;
        this.ossReferenceController = ossReferenceController;
        this.sqlToolsController = sqlToolsController;
        this.warehouseSyncController = warehouseSyncController;
        this.taskController = taskController;
    }

    /** 返回关注、OSS、SQL 工具、数仓与任务域全部 12 个内部 RPC 的适配函数 */
    @Override
    public Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> endpoints() {
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> entries = new LinkedHashMap<>();
        entries.put(path(FOCUS_SERVICE, "GetFollowerIds"), ctx -> ctx.data(focusController.getFollowerIds(
            ctx.requireLong("user_id"), ctx.paramLong(0L, "after_id"), ctx.paramInt(500, "limit"))));
        entries.put(path(FOCUS_SERVICE, "GetUserFollowerCount"), ctx -> ctx.data(
            focusController.getFollowerCountInternal(ctx.requireLong("user_id"))));
        entries.put(path(FOCUS_SERVICE, "GetFollowersInPeriod"), ctx -> ctx.data(
            focusController.getFollowersInPeriod(ctx.requireLong("user_id"),
                ctx.requireDateTime("start_date"), ctx.requireDateTime("end_date"))));
        entries.put(path(FOCUS_SERVICE, "GetAuthorFollowStatistics"), ctx -> ctx.data(
            focusController.getAuthorFollowStatistics(ctx.requireLong("user_id"), ctx.requireDate("as_of"))));
        entries.put(path(FOCUS_SERVICE, "GetNeo4jSyncFocus"), ctx -> ctx.data(
            focusController.getNeo4jSyncFocus(ctx.paramString(null, "updated_after"))));

        entries.put(path(OSS_SERVICE, "ListOssReferenceUrls"),
            ctx -> ctx.data(ossReferenceController.listOssReferenceUrls()));

        entries.put(path(SQLTOOLS_SERVICE, "GetTables"),
            ctx -> ctx.data(sqlToolsController.getTables(ctx.paramString(null, "table"))));
        entries.put(path(SQLTOOLS_SERVICE, "ExecuteQuery"), ctx -> ctx.data(
            sqlToolsController.executeQuery(ctx.validatedBody(SqlQueryDTO.class))));

        entries.put(path(WAREHOUSE_SERVICE, "SyncWarehouse"), ctx -> ctx.data(warehouseSyncController.sync(
            ctx.requiredString("resource"), ctx.paramDateTime(DEFAULT_UPDATED_AFTER, "updated_after"),
            ctx.paramInt(1, "page"), ctx.paramInt(1000, "size"))));

        entries.put(path(TASK_SERVICE, "TriggerTokenCleanup"),
            ctx -> ctx.data(taskController.executeTokenCleanup()));
        entries.put(path(TASK_SERVICE, "TriggerNotificationOutbox"),
            ctx -> ctx.data(taskController.executeNotificationOutbox()));
        entries.put(path(TASK_SERVICE, "TriggerSyncOutbox"),
            ctx -> ctx.data(taskController.executeSyncOutbox()));
        return Map.copyOf(entries);
    }
}
