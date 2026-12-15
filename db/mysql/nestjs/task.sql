-- ============================================================
-- NestJS 服务 - 定时任务与手动同步记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS `task` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '记录ID',
    `service` VARCHAR(32) NOT NULL COMMENT '上报服务：spring/gozero/nestjs/fastapi',
    `task_name` VARCHAR(64) NOT NULL COMMENT '任务名，如 es-sync、vector-sync、api-log-cleanup',
    `trigger_type` VARCHAR(16) NOT NULL COMMENT '触发方式：scheduled/manual',
    `status` VARCHAR(16) NOT NULL COMMENT '执行结果：success/failure',
    `operator_id` BIGINT COMMENT '手动触发时的操作人ID，定时任务为空',
    `started_at` DATETIME(6) COMMENT '任务开始时间',
    `finished_at` DATETIME(6) COMMENT '任务结束时间',
    `duration_ms` INT COMMENT '执行耗时（毫秒）',
    `error_message` VARCHAR(512) COMMENT '失败原因摘要，成功时为空',
    `detail` JSON COMMENT '任务补充信息，如删除条数、同步范围',
    `trace_id` VARCHAR(64) COMMENT '链路追踪 trace_id',
    `create_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '记录创建时间',
    PRIMARY KEY (`id`),
    KEY `idx_task_run_service_task_created` (`service`, `task_name`, `create_at`),
    KEY `idx_task_run_trigger_created` (`trigger_type`, `create_at`),
    KEY `idx_task_run_status_created` (`status`, `create_at`),
    KEY `idx_task_run_created_at` (`create_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = '定时任务与手动同步记录表';
