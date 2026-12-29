import { AmqpConnection } from "@golevelup/nestjs-rabbitmq";
import { Injectable, OnModuleDestroy } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import { InjectRepository } from "@nestjs/typeorm";
import { Cron } from "@nestjs/schedule";
import { trace } from "@opentelemetry/api";
import { ClsService } from "nestjs-cls";
import { Repository } from "typeorm";
import { Defaults, ErrorIds, Messages, RedisKeys } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { LoggerService } from "src/module/common/logger";
import {
  taskDuration,
  taskLastSuccess,
  taskRuns,
} from "src/module/common/telemetry";
import { ApiLogService } from "src/module/business/apiLog";
import { RedisService } from "src/module/common/redis";
import { OssObjectService } from "src/module/system/ossObject";
import { Task } from "./entities/task.entity";
import type { TaskRunInput } from "./task.interface";

/**
 * 定时任务服务，通过 Cron 定时并配合 Redis 分布式锁清理过期的 API 日志与文章日志，并投递任务执行记录
 */
@Injectable()
export class TaskService implements OnModuleDestroy {
  /** 手动触发后在后台执行的任务 Promise 集合，停机时等待其在途与解锁收尾完成 */
  private readonly backgroundTasks = new Set<Promise<void>>();

  constructor(
    private readonly apiLogService: ApiLogService,
    private readonly redisService: RedisService,
    private readonly logger: LoggerService,
    private readonly ossObjectService: OssObjectService,
    private readonly configService: ConfigService,
    private readonly amqpConnection: AmqpConnection,
    @InjectRepository(Task)
    private readonly taskRepository: Repository<Task>,
    private readonly clsService: ClsService,
  ) {}

  /**
   * 停机时等待当前在途手动后台任务与解锁全部完成，超过有界超时后记录告警并继续关闭
   */
  async onModuleDestroy(): Promise<void> {
    if (this.backgroundTasks.size === 0) {
      return;
    }
    const inFlight: Promise<void>[] = Array.from(this.backgroundTasks);
    let timer: NodeJS.Timeout | undefined;
    const timeout: Promise<void> = new Promise<void>((resolve): void => {
      timer = setTimeout((): void => {
        this.logger.warning(
          Messages.TASK_SHUTDOWN_DRAIN_TIMEOUT(
            Defaults.TASK_SHUTDOWN_DRAIN_TIMEOUT_MS,
          ),
        );
        resolve();
      }, Defaults.TASK_SHUTDOWN_DRAIN_TIMEOUT_MS);
      timer.unref?.();
    });
    try {
      await Promise.race([Promise.all(inFlight).then((): void => {}), timeout]);
    } finally {
      if (timer !== undefined) {
        clearTimeout(timer);
      }
    }
  }

  /**
   * 每天凌晨2点执行的调度入口，负责分布式锁获取与释放、运行次数与耗时指标等后台处理，并调用日志清理逻辑
   * Cron 表达式: 秒 分 时 日 月 星期
   * '0 0 2 * * *' = 每天凌晨2点，频率提高后单次清理量小，且错过单次窗口仅影响一天
   * Service 层分批删除，锁过期时间只需覆盖单日清理时长
   * 使用 Redis 分布式锁，保证多实例部署时只有一个实例执行
   */
  @Cron("0 0 2 * * *")
  async cleanupOldApiLogs(): Promise<void> {
    // 定时任务没有请求入口，手动开启 CLS 上下文与根 span，让本次执行的日志关联到同一个 trace_id
    await this.clsService.run(async () => {
      await trace
        .getTracer(Defaults.OTEL_TRACER_NAME)
        .startActiveSpan("job:api-log-cleanup", async (span) => {
          try {
            await this.runCleanupWithLock(Defaults.TASK_TRIGGER_SCHEDULED);
          } catch (error: unknown) {
            span.recordException(error as Error);
            throw error;
          } finally {
            span.end();
          }
        });
    });
  }

  /**
   * 每 10 分钟执行的 OSS 对象清理调度入口：清理无引用对象与 OSS 孤儿
   * Cron 表达式: 秒 分 时 日 月 星期，分钟字段按 10 分钟步长，即每小时的第 0、10、20…50 分执行
   * 对象仍受 1 小时宽限期保护（Defaults.OSS_CLEANUP_GRACE_MS），新建对象不会被立即清理
   * 默认 dry-run 只扫描不删除，需通过 task.oss_cleanup_dry_run=false 显式开启删除
   */
  @Cron("0 */10 * * * *")
  async cleanupOssObjects(): Promise<void> {
    await this.clsService.run(async () => {
      await trace
        .getTracer(Defaults.OTEL_TRACER_NAME)
        .startActiveSpan("job:oss-cleanup", async (span) => {
          try {
            await this.runOssCleanupWithLock(Defaults.TASK_TRIGGER_SCHEDULED);
          } catch (error: unknown) {
            span.recordException(error as Error);
            throw error;
          } finally {
            span.end();
          }
        });
    });
  }

  /**
   * OSS 清理的完整流程：读取 dry-run 开关、分布式锁、指标与异常处理
   */
  private async runOssCleanupWithLock(triggerType: string): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_OSS_CLEANUP;
    await this.redisService.runWithLock(
      lockKey,
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      () => this.executeOssCleanup(triggerType),
      {
        wait: false,
        heartbeat: true,
        onLocked: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
          ),
        onSkipped: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_FAIL.replace("%s", lockKey),
          ),
        onReleased: (released: boolean) =>
          this.logger.info(
            released
              ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
              : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
          ),
      },
    );
  }

  /**
   * 执行一次 OSS 清理，记录成功失败指标并投递任务执行记录
   */
  private async executeOssCleanup(triggerType: string): Promise<void> {
    const startedAt: bigint = process.hrtime.bigint();
    const startedAtMillis: number = Date.now();
    let result: string = Defaults.TASK_STATUS_SUCCESS;
    let errorMessage: string | null = null;
    let detail: Record<string, unknown> | null = null;

    try {
      const dryRun: boolean = this.isOssCleanupDryRun();
      this.logger.info(Messages.OSS_CLEANUP_START(dryRun));
      const outcome: unknown = await this.ossObjectService.cleanup(dryRun);
      const outcomeRecord: Record<string, unknown> =
        outcome && typeof outcome === "object"
          ? (outcome as Record<string, unknown>)
          : {};
      detail = { dry_run: dryRun, ...outcomeRecord };
    } catch (error: unknown) {
      result = Defaults.TASK_STATUS_FAILURE;
      const message: string =
        error instanceof Error ? error.message : String(error);
      errorMessage = message;
      this.logger.error(Messages.OSS_CLEANUP_FAILED(message));
    } finally {
      taskRuns.labels("oss-cleanup", result).inc();
      if (result === Defaults.TASK_STATUS_SUCCESS) {
        taskLastSuccess.labels("oss-cleanup").setToCurrentTime();
      }
      taskDuration
        .labels("oss-cleanup")
        .observe(Number(process.hrtime.bigint() - startedAt) / 1_000_000_000);
      await this.publishTaskAudit(
        Defaults.TASK_NAME_OSS_CLEANUP,
        triggerType,
        result,
        startedAtMillis,
        detail,
        errorMessage,
      );
    }
  }

  /**
   * 读取 OSS 清理 dry-run 开关，缺省为 true，仅显式配置为 false 才执行真实删除
   */
  private isOssCleanupDryRun(): boolean {
    const value: unknown = this.configService.get<unknown>(
      "task.oss_cleanup_dry_run",
    );
    if (value === false || value === "false" || value === 0 || value === "0") {
      return false;
    }
    return true;
  }

  /**
   * 清理任务的完整流程：分布式锁获取与释放、运行次数与耗时指标、锁相关日志
   */
  private async runCleanupWithLock(triggerType: string): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_API_LOG_CLEANUP;
    await this.redisService.runWithLock(
      lockKey,
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      () => this.executeApiLogCleanupWithMetrics(triggerType),
      {
        wait: false,
        heartbeat: true,
        onLocked: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
          ),
        onSkipped: () =>
          this.logger.info(
            Messages.REDIS_LOCK_ACQUIRE_FAIL.replace("%s", lockKey),
          ),
        onReleased: (released: boolean) =>
          this.logger.info(
            released
              ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
              : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
          ),
      },
    );
  }

  /**
   * 执行一次 API 日志清理并记录成功失败指标与任务执行记录，供定时与手动触发共用
   */
  private async executeApiLogCleanupWithMetrics(
    triggerType: string,
  ): Promise<void> {
    const startedAt: bigint = process.hrtime.bigint();
    const startedAtMillis: number = Date.now();
    let result: string = Defaults.TASK_STATUS_SUCCESS;
    let errorMessage: string | null = null;
    let detail: Record<string, unknown> | null = null;

    try {
      const deletedCount: number = await this.executeApiLogCleanup();
      detail = { deleted_count: deletedCount };
    } catch (error: unknown) {
      result = Defaults.TASK_STATUS_FAILURE;
      const message: string =
        error instanceof Error ? error.message : String(error);
      errorMessage = message;
      this.logger.error(Messages.API_LOG_CLEANUP_FAILED(message));
    } finally {
      taskRuns.labels("api-log-cleanup", result).inc();
      if (result === Defaults.TASK_STATUS_SUCCESS) {
        taskLastSuccess.labels("api-log-cleanup").setToCurrentTime();
      }
      taskDuration
        .labels("api-log-cleanup")
        .observe(Number(process.hrtime.bigint() - startedAt) / 1_000_000_000);
      await this.publishTaskAudit(
        Defaults.TASK_NAME_API_LOG_CLEANUP,
        triggerType,
        result,
        startedAtMillis,
        detail,
        errorMessage,
      );
    }
  }

  /**
   * 手动触发一次 API 日志清理任务，供控制器调用
   * 手动场景有限等待前一个任务释放锁，超时抛 409 忙碌异常，拿到锁后后台异步执行
   */
  async triggerApiLogCleanup(): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_API_LOG_CLEANUP;
    const expireSeconds = Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE;
    const lockValue = await this.acquireManualLock(lockKey, expireSeconds);
    this.logger.info(
      Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
    );
    this.runManualTaskWithLock(
      lockKey,
      lockValue,
      expireSeconds,
      () => this.executeApiLogCleanupWithMetrics(Defaults.TASK_TRIGGER_MANUAL),
      Messages.API_LOG_CLEANUP_FAILED,
    );
  }

  /**
   * 手动触发一次 OSS 对象清理任务，供控制器调用
   * 手动场景有限等待前一个任务释放锁，超时抛 409 忙碌异常，持锁期间心跳续期并在后台异步执行
   */
  async triggerOssCleanup(): Promise<void> {
    const lockKey = RedisKeys.LOCK_TASK_OSS_CLEANUP;
    const expireSeconds = Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE;
    const lockValue = await this.acquireManualLock(lockKey, expireSeconds);
    this.logger.info(
      Messages.REDIS_LOCK_ACQUIRE_SUCCESS.replace("%s", lockKey),
    );
    this.runManualTaskWithLock(
      lockKey,
      lockValue,
      expireSeconds,
      () => this.executeOssCleanup(Defaults.TASK_TRIGGER_MANUAL),
      Messages.OSS_CLEANUP_FAILED,
    );
  }

  /**
   * 有限等待获取手动任务分布式锁，超时抛出明确的业务忙碌异常
   */
  private async acquireManualLock(
    lockKey: string,
    expireSeconds: number,
  ): Promise<string> {
    const lockValue: string | null = await this.redisService.acquireLock(
      lockKey,
      expireSeconds,
      Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
      Defaults.LOCK_TASK_WAIT_MAX_MS,
    );
    if (lockValue === null) {
      throw BusinessException.conflict(Messages.TASK_BUSY, ErrorIds.TASK_BUSY);
    }
    return lockValue;
  }

  /**
   * 在后台持锁执行手动任务并心跳续期，登记在途 Promise 供停机排空，结束后等待释放锁完成且失败只记录日志
   */
  private runManualTaskWithLock(
    lockKey: string,
    lockValue: string,
    expireSeconds: number,
    task: () => Promise<void>,
    formatError: (message: string) => string,
  ): void {
    const running: Promise<void> = (async (): Promise<void> => {
      try {
        await this.redisService.withLockHeartbeat(
          lockKey,
          lockValue,
          expireSeconds,
          task,
        );
      } catch (error: unknown) {
        const errorMessage: string =
          error instanceof Error ? error.message : String(error);
        this.logger.error(formatError(errorMessage));
      } finally {
        try {
          const released: boolean = await this.redisService.unlock(
            lockKey,
            lockValue,
          );
          this.logger.info(
            released
              ? Messages.REDIS_LOCK_RELEASE_SUCCESS.replace("%s", lockKey)
              : Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey),
          );
        } catch (error: unknown) {
          this.logger.error(
            Messages.REDIS_LOCK_RELEASE_FAIL.replace("%s", lockKey) +
              String(error),
          );
        }
      }
    })();
    this.backgroundTasks.add(running);
    void running.then(
      (): void => {
        this.backgroundTasks.delete(running);
      },
      (): void => {
        this.backgroundTasks.delete(running);
      },
    );
  }

  /**
   * API 日志清理的业务逻辑，按保留期限计算过期时间点并分批删除过期日志，返回删除条数
   */
  async executeApiLogCleanup(): Promise<number> {
    this.logger.info(Messages.TASK_CLEAN);

    // 计算保留期限对应的过期时间点
    const expireBefore: Date = new Date();
    expireBefore.setMonth(
      expireBefore.getMonth() - Defaults.LOG_RETENTION_MONTHS,
    );

    // 通过 ApiLogService 清理日志（不再直接操作 Model，消除跨层引用）
    const deletedCount: number =
      await this.apiLogService.cleanupOldLogs(expireBefore);

    this.logger.info(Messages.API_LOG_CLEANUP_COMPLETED(deletedCount));
    return deletedCount;
  }

  /**
   * 写入一条任务执行记录，写入失败只记录日志不向上抛出
   */
  async writeTaskRun(input: TaskRunInput): Promise<void> {
    try {
      await this.taskRepository.insert({
        service: input.service.slice(0, 32),
        task_name: input.taskName.slice(0, 64),
        trigger_type: input.triggerType.slice(0, 16),
        status: input.status.slice(0, 16),
        operator_id:
          input.operatorId === null ? null : String(input.operatorId),
        started_at: input.startedAt,
        finished_at: input.finishedAt,
        duration_ms: input.durationMs,
        error_message: input.errorMessage
          ? input.errorMessage.slice(0, 512)
          : null,
        detail: input.detail,
        trace_id: input.traceId ? input.traceId.slice(0, 64) : null,
      });
    } catch (error: unknown) {
      const errorMessage: string =
        error instanceof Error ? error.message : String(error);
      this.logger.error(Messages.TASK_RUN_SAVE_FAILED + errorMessage);
    }
  }

  /**
   * 投递任务执行记录到 MQ，投递失败只记录告警不影响任务主流程
   */
  private async publishTaskAudit(
    taskName: string,
    triggerType: string,
    status: string,
    startedAtMillis: number,
    detail: Record<string, unknown> | null,
    errorMessage: string | null,
  ): Promise<void> {
    try {
      const finishedAtMillis: number = Date.now();
      await this.amqpConnection.publish(
        "",
        Defaults.RABBITMQ_TASK_RUN_RECORD_QUEUE,
        {
          service: Defaults.TASK_SERVICE_NAME,
          taskName,
          triggerType,
          status,
          operatorId: null,
          startedAt: new Date(startedAtMillis).toISOString(),
          finishedAt: new Date(finishedAtMillis).toISOString(),
          durationMs: Math.max(0, finishedAtMillis - startedAtMillis),
          detail,
          errorMessage: errorMessage ? errorMessage.slice(0, 512) : null,
        },
      );
    } catch (error: unknown) {
      const message: string =
        error instanceof Error ? error.message : String(error);
      this.logger.warning(Messages.TASK_RUN_PUBLISH_FAILED + message);
    }
  }
}
