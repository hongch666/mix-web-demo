import { RabbitSubscribe } from "@golevelup/nestjs-rabbitmq";
import { Injectable } from "@nestjs/common";
import { trace } from "@opentelemetry/api";
import { ClsService } from "nestjs-cls";
import { Defaults, Messages } from "src/common/constants";
import { LoggerService } from "src/module/common/logger";
import { TaskService } from "./task.service";
import type { TaskRunInput, TaskRunMessage } from "./task.interface";

type RawTaskRunMessage = Partial<TaskRunMessage> & {
  task_name?: string;
  trigger_type?: string;
  operator_id?: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  error_message?: string | null;
  trace_id?: string | null;
};

/**
 * 消费 RabbitMQ 的任务执行记录消息并写入 MySQL
 */
@Injectable()
export class TaskConsumerService {
  /** 注入任务服务与日志服务 */
  constructor(
    private readonly taskService: TaskService,
    private readonly logger: LoggerService,
    private readonly clsService: ClsService,
  ) {}

  /**
   * 订阅任务执行记录队列，兼容对象与 JSON 字符串两种消息格式
   */
  @RabbitSubscribe({
    queue: Defaults.RABBITMQ_TASK_RUN_RECORD_QUEUE,
  })
  async handleTaskMessage(msg: unknown): Promise<void> {
    await this.clsService.run(async () => {
      await trace
        .getTracer(Defaults.OTEL_TRACER_NAME)
        .startActiveSpan("mq:task-consume", async (span) => {
          try {
            await this.processMessage(msg);
          } finally {
            span.end();
          }
        });
    });
  }

  /**
   * 归一化任务执行记录消息字段并校验必填项，合法时写入数据库
   */
  private async processMessage(msg: unknown): Promise<void> {
    try {
      const raw: RawTaskRunMessage =
        typeof msg === "string"
          ? (JSON.parse(msg) as RawTaskRunMessage)
          : (msg as RawTaskRunMessage);
      const service: string = (raw.service ?? "").trim();
      const taskName: string = (raw.taskName ?? raw.task_name ?? "").trim();
      const triggerType: string = (
        raw.triggerType ??
        raw.trigger_type ??
        ""
      ).trim();
      const status: string = (raw.status ?? "").trim();
      if (!service || !taskName || !triggerType || !status) {
        this.logger.warning(Messages.TASK_RUN_MESSAGE_INVALID);
        return;
      }
      const operatorValue: number | null | undefined =
        raw.operatorId ?? raw.operator_id;
      const input: TaskRunInput = {
        service,
        taskName,
        triggerType,
        status,
        operatorId:
          typeof operatorValue === "number" && Number.isFinite(operatorValue)
            ? operatorValue
            : null,
        startedAt: this.parseDate(raw.startedAt ?? raw.started_at),
        finishedAt: this.parseDate(raw.finishedAt ?? raw.finished_at),
        durationMs: this.parseNumber(raw.durationMs ?? raw.duration_ms),
        errorMessage: raw.errorMessage ?? raw.error_message ?? null,
        detail:
          raw.detail &&
          typeof raw.detail === "object" &&
          !Array.isArray(raw.detail)
            ? raw.detail
            : null,
        traceId: raw.traceId ?? raw.trace_id ?? null,
      };
      await this.taskService.writeTaskRun(input);
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(
        Messages.TASK_RUN_MESSAGE_INVALID_DETAIL + errorMessage,
      );
    }
  }

  /**
   * 解析 ISO 时间字符串，非法或缺失时返回 null
   */
  private parseDate(value: string | null | undefined): Date | null {
    if (!value) {
      return null;
    }
    const parsed: Date = new Date(value);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }

  /**
   * 归一化耗时数值，非有限数字时返回 null
   */
  private parseNumber(value: number | null | undefined): number | null {
    return typeof value === "number" && Number.isFinite(value)
      ? Math.max(0, Math.round(value))
      : null;
  }
}
