package com.hcsy.spring.entity.event;

import java.util.Map;

import com.fasterxml.jackson.annotation.JsonInclude;
import lombok.Builder;
import lombok.Data;

/**
 * 任务执行记录消息，由定时任务与手动任务触发方投递到 task-record-queue，字段名与 NestJS 消费者约定一致
 */
@Data
@Builder
@JsonInclude(JsonInclude.Include.NON_NULL)
public class TaskRunRecordMessage {

    /** 上报服务名 */
    private String service;

    /** 任务名，如 token-cleanup */
    private String taskName;

    /** 触发方式：scheduled/manual */
    private String triggerType;

    /** 执行结果：success/failure */
    private String status;

    /** 手动触发时的操作人 ID */
    private Long operatorId;

    /** 开始时间，ISO-8601 字符串 */
    private String startedAt;

    /** 结束时间，ISO-8601 字符串 */
    private String finishedAt;

    /** 执行耗时（毫秒） */
    private Long durationMs;

    /** 失败原因摘要 */
    private String errorMessage;

    /** 任务补充信息 */
    private Map<String, Object> detail;
}
