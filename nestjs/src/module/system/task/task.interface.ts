/**
 * 任务执行记录 MQ 消息结构，字段使用驼峰命名，兼容历史下划线字段
 */
export interface TaskRunMessage {
  /** 上报服务 */
  service: string;
  /** 任务名 */
  taskName: string;
  /** 触发方式 */
  triggerType: string;
  /** 执行结果 */
  status: string;
  /** 手动触发操作人ID */
  operatorId?: number | null;
  /** 开始时间 ISO 字符串 */
  startedAt?: string | null;
  /** 结束时间 ISO 字符串 */
  finishedAt?: string | null;
  /** 执行耗时（毫秒） */
  durationMs?: number | null;
  /** 失败原因摘要 */
  errorMessage?: string | null;
  /** 任务补充信息 */
  detail?: Record<string, unknown> | null;
  /** 链路追踪 trace_id */
  traceId?: string | null;
}

/**
 * 写入任务执行记录表所需的归一化字段
 */
export interface TaskRunInput {
  /** 上报服务 */
  service: string;
  /** 任务名 */
  taskName: string;
  /** 触发方式 */
  triggerType: string;
  /** 执行结果 */
  status: string;
  /** 手动触发操作人ID */
  operatorId: number | null;
  /** 开始时间 */
  startedAt: Date | null;
  /** 结束时间 */
  finishedAt: Date | null;
  /** 执行耗时（毫秒） */
  durationMs: number | null;
  /** 失败原因摘要 */
  errorMessage: string | null;
  /** 任务补充信息 */
  detail: Record<string, unknown> | null;
  /** 链路追踪 trace_id */
  traceId: string | null;
}
