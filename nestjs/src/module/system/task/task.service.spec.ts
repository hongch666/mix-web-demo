/* eslint-disable @typescript-eslint/no-explicit-any */

jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
import { Defaults, ErrorIds, Messages, RedisKeys } from "src/common/constants";
import { TaskService } from "./task.service";

/**
 * 构造 CLS 服务替身，直接执行回调并记录调用次数
 */
function buildCls(): any {
  return {
    run: jest.fn(async (fn: () => Promise<unknown>): Promise<unknown> => fn()),
  };
}

/**
 * 构造 TaskService 测试实例，新增 CLS 依赖用桩替换
 */
function buildService(
  api: any,
  redis: any,
  ossCleanup: any = { cleanup: jest.fn() },
  config: any = { get: jest.fn().mockReturnValue(true) },
  amqp: any = { publish: jest.fn().mockResolvedValue(true) },
  repository: any = { insert: jest.fn().mockResolvedValue(undefined) },
  cls: any = buildCls(),
): TaskService {
  return new TaskService(
    api,
    redis,
    { info: jest.fn(), error: jest.fn(), warning: jest.fn() } as any,
    ossCleanup,
    config,
    amqp,
    repository,
    cls,
  );
}

/**
 * 构造 RedisService 分布式锁替身，按是否抢到锁决定是否执行任务
 */
function buildRedis(acquired: boolean = true): any {
  return {
    runWithLock: jest
      .fn()
      .mockImplementation(
        async (
          _key: string,
          _expire: number,
          task: () => Promise<void>,
        ): Promise<{ acquired: boolean; released: boolean | null }> => {
          if (!acquired) {
            return { acquired: false, released: null };
          }
          await task();
          return { acquired: true, released: true };
        },
      ),
    acquireLock: jest
      .fn()
      .mockResolvedValue(acquired ? "unit-test-lock" : null),
    withLockHeartbeat: jest
      .fn()
      .mockImplementation(
        async (
          _key: string,
          _value: string,
          _expire: number,
          task: () => Promise<void>,
        ): Promise<void> => task(),
      ),
    unlock: jest.fn().mockResolvedValue(true),
  };
}

describe("TaskService", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 验证日志清理锁竞争时跳过执行
  it("API 日志清理锁竞争时跳过", async () => {
    const api = { cleanupOldLogs: jest.fn() };
    const redis = buildRedis(false);
    const cls = buildCls();
    await buildService(
      api,
      redis,
      undefined,
      undefined,
      undefined,
      undefined,
      cls,
    ).cleanupOldApiLogs();
    expect(cls.run).toHaveBeenCalledTimes(1);
    expect(api.cleanupOldLogs).not.toHaveBeenCalled();
    expect(redis.runWithLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_API_LOG_CLEANUP,
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      expect.any(Function),
      expect.objectContaining({ wait: false }),
    );
  });

  // 验证获取锁后执行日志清理并释放锁
  it("获取锁后执行 API 日志清理并释放锁", async () => {
    const api = { cleanupOldLogs: jest.fn().mockResolvedValue(2) };
    const redis = buildRedis();
    await buildService(api, redis).cleanupOldApiLogs();
    expect(api.cleanupOldLogs).toHaveBeenCalled();
    expect(redis.runWithLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_API_LOG_CLEANUP,
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      expect.any(Function),
      expect.objectContaining({ wait: false, heartbeat: true }),
    );
  });

  // 验证 OSS 清理默认 dry-run：调用清理服务时传入 true
  it("OSS 清理默认以 dry-run 执行", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = buildRedis();
    const config = { get: jest.fn().mockReturnValue(true) };
    const cls = buildCls();
    await buildService(
      {},
      redis,
      cleanup,
      config,
      undefined,
      undefined,
      cls,
    ).cleanupOssObjects();
    expect(cls.run).toHaveBeenCalledTimes(1);
    expect(cleanup.cleanup).toHaveBeenCalledWith(true);
    expect(redis.runWithLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_OSS_CLEANUP,
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      expect.any(Function),
      expect.objectContaining({ wait: false, heartbeat: true }),
    );
  });

  // 验证显式关闭 dry-run 后执行真实删除
  it("配置 dry-run=false 时执行真实删除", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = buildRedis();
    const config = { get: jest.fn().mockReturnValue(false) };
    await buildService({}, redis, cleanup, config).cleanupOssObjects();
    expect(cleanup.cleanup).toHaveBeenCalledWith(false);
  });

  // 验证 OSS 清理锁竞争时不调用清理服务
  it("OSS 清理锁竞争时跳过", async () => {
    const cleanup = { cleanup: jest.fn() };
    const redis = buildRedis(false);
    await buildService({}, redis, cleanup).cleanupOssObjects();
    expect(cleanup.cleanup).not.toHaveBeenCalled();
    expect(redis.runWithLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_OSS_CLEANUP,
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      expect.any(Function),
      expect.objectContaining({ wait: false, heartbeat: true }),
    );
  });

  // 验证手动触发 API 日志清理有限等待锁后在后台持锁执行并释放
  it("手动触发 API 日志清理有限等待锁并后台执行", async () => {
    const api = { cleanupOldLogs: jest.fn().mockResolvedValue(1) };
    const redis = buildRedis();
    const service = buildService(api, redis);

    await service.triggerApiLogCleanup();
    await service.onModuleDestroy();

    expect(redis.acquireLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_API_LOG_CLEANUP,
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
      Defaults.LOCK_TASK_WAIT_MAX_MS,
    );
    expect(redis.withLockHeartbeat).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_API_LOG_CLEANUP,
      "unit-test-lock",
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      expect.any(Function),
    );
    expect(redis.unlock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_API_LOG_CLEANUP,
      "unit-test-lock",
    );
    expect(api.cleanupOldLogs).toHaveBeenCalled();
  });

  // 验证手动触发 OSS 清理有限等待锁并带心跳续期后台执行
  it("手动触发 OSS 清理有限等待锁并心跳续期", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = buildRedis();
    const service = buildService({}, redis, cleanup);

    await service.triggerOssCleanup();
    await service.onModuleDestroy();

    expect(redis.acquireLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_OSS_CLEANUP,
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
      Defaults.LOCK_TASK_WAIT_MAX_MS,
    );
    expect(redis.withLockHeartbeat).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_OSS_CLEANUP,
      "unit-test-lock",
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      expect.any(Function),
    );
    expect(redis.unlock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_OSS_CLEANUP,
      "unit-test-lock",
    );
    expect(cleanup.cleanup).toHaveBeenCalledWith(true);
  });

  // 手动触发等待锁超时抛明确 409 忙碌异常，不留下后台轮询
  it("手动触发等待锁超时抛出 409 忙碌异常", async () => {
    const redis = buildRedis(false);
    const service = buildService({}, redis);

    const triggers: Array<() => Promise<void>> = [
      () => service.triggerApiLogCleanup(),
      () => service.triggerOssCleanup(),
    ];
    for (const trigger of triggers) {
      await expect(trigger()).rejects.toMatchObject({
        status: 409,
        message: Messages.TASK_BUSY,
        error: ErrorIds.TASK_BUSY,
      });
    }
    expect(redis.withLockHeartbeat).not.toHaveBeenCalled();
    expect(redis.unlock).not.toHaveBeenCalled();
  });

  // 验证手动触发清理后投递的任务执行记录包含正确任务名、触发方式与结果
  it("手动触发 API 日志清理后投递任务执行记录", async () => {
    const api = { cleanupOldLogs: jest.fn().mockResolvedValue(3) };
    const redis = buildRedis();
    const amqp = { publish: jest.fn().mockResolvedValue(true) };
    const service = buildService(api, redis, undefined, undefined, amqp);

    await service.triggerApiLogCleanup();
    await service.onModuleDestroy();

    expect(amqp.publish).toHaveBeenCalledWith(
      "",
      Defaults.RABBITMQ_TASK_RUN_RECORD_QUEUE,
      expect.objectContaining({
        service: Defaults.TASK_SERVICE_NAME,
        taskName: Defaults.TASK_NAME_API_LOG_CLEANUP,
        triggerType: Defaults.TASK_TRIGGER_MANUAL,
        status: Defaults.TASK_STATUS_SUCCESS,
        detail: { deleted_count: 3 },
      }),
    );
  });

  // 验证清理失败时任务执行记录标记为失败并附带错误摘要
  it("清理失败时投递失败状态的任务执行记录", async () => {
    const cleanup = {
      cleanup: jest.fn().mockRejectedValue(new Error("oss unavailable")),
    };
    const redis = buildRedis();
    const amqp = { publish: jest.fn().mockResolvedValue(true) };
    const service = buildService({}, redis, cleanup, undefined, amqp);

    await service.cleanupOssObjects();

    expect(amqp.publish).toHaveBeenCalledWith(
      "",
      Defaults.RABBITMQ_TASK_RUN_RECORD_QUEUE,
      expect.objectContaining({
        taskName: Defaults.TASK_NAME_OSS_CLEANUP,
        triggerType: Defaults.TASK_TRIGGER_SCHEDULED,
        status: Defaults.TASK_STATUS_FAILURE,
        errorMessage: "oss unavailable",
      }),
    );
  });

  // 验证写入任务执行记录时转换字段与时间
  it("写入任务执行记录并转换时间与操作人字段", async () => {
    const repository = { insert: jest.fn().mockResolvedValue(undefined) };
    const service = buildService(
      {},
      buildRedis(),
      undefined,
      undefined,
      undefined,
      repository,
    );
    const startedAt = new Date("2026-01-01T00:00:00.000Z");
    const finishedAt = new Date("2026-01-01T00:00:01.000Z");

    await service.writeTaskRun({
      service: "fastapi",
      taskName: "vector-sync",
      triggerType: "manual",
      status: "success",
      operatorId: 7,
      startedAt,
      finishedAt,
      durationMs: 1000,
      errorMessage: null,
      detail: { id_count: 3 },
      traceId: "trace-1",
    });

    expect(repository.insert).toHaveBeenCalledWith({
      service: "fastapi",
      task_name: "vector-sync",
      trigger_type: "manual",
      status: "success",
      operator_id: "7",
      started_at: startedAt,
      finished_at: finishedAt,
      duration_ms: 1000,
      error_message: null,
      detail: { id_count: 3 },
      trace_id: "trace-1",
    });
  });

  // 验证任务执行记录写入异常时只记录错误日志不向上抛出
  it("写入任务执行记录异常时只记录日志", async () => {
    const repository = {
      insert: jest.fn().mockRejectedValue(new Error("mysql down")),
    };
    const logger = { info: jest.fn(), error: jest.fn(), warning: jest.fn() };
    const service = new TaskService(
      {} as any,
      buildRedis(),
      logger as any,
      { cleanup: jest.fn() } as any,
      { get: jest.fn() } as any,
      { publish: jest.fn() } as any,
      repository as any,
      buildCls(),
    );

    await expect(
      service.writeTaskRun({
        service: "spring",
        taskName: "token-cleanup",
        triggerType: "scheduled",
        status: "failure",
        operatorId: null,
        startedAt: null,
        finishedAt: null,
        durationMs: null,
        errorMessage: "boom",
        detail: null,
        traceId: null,
      }),
    ).resolves.toBeUndefined();
    expect(logger.error).toHaveBeenCalledWith(
      expect.stringContaining("mysql down"),
    );
  });

  // 手动任务后台解锁失败时只记录错误日志，不产生未处理异常
  it("手动任务后台解锁失败时只记录日志", async () => {
    const redis = buildRedis();
    redis.unlock.mockRejectedValueOnce(new Error("redis down"));
    const logger = { info: jest.fn(), error: jest.fn(), warning: jest.fn() };
    const service = buildService(
      { cleanupOldLogs: jest.fn().mockResolvedValue(0) },
      redis,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
    );
    (service as unknown as { logger: any }).logger = logger;

    await service.triggerApiLogCleanup();
    await service.onModuleDestroy();

    expect(logger.error).toHaveBeenCalledWith(
      expect.stringContaining("redis down"),
    );
  });

  // 停机 drain 会等待在途手动任务执行完并完成 unlock 后才返回
  it("停机 drain 等待在途手动任务与解锁完成", async () => {
    let finishCleanup!: (value: number) => void;
    const cleanupGate = new Promise<number>((resolve): void => {
      finishCleanup = resolve;
    });
    const api = { cleanupOldLogs: jest.fn().mockReturnValue(cleanupGate) };
    const redis = buildRedis();
    const service = buildService(api, redis);

    await service.triggerApiLogCleanup();
    let drained = false;
    const destroying = service.onModuleDestroy().then((): void => {
      drained = true;
    });
    for (let i = 0; i < 5; i += 1) {
      await Promise.resolve();
    }
    expect(redis.unlock).not.toHaveBeenCalled();
    expect(drained).toBe(false);

    finishCleanup(2);
    await destroying;
    expect(redis.unlock).toHaveBeenCalledTimes(1);
    expect(api.cleanupOldLogs).toHaveBeenCalledTimes(1);
  });

  // 手动任务超时未完成时 drain 在设定超时后记录告警并继续关闭，测试通过手动触发定时器回调不等待真实时间
  it("停机 drain 超时兜底记录告警并清理定时器", async () => {
    let finishCleanup!: (value: number) => void;
    const cleanupGate = new Promise<number>((resolve): void => {
      finishCleanup = resolve;
    });
    const api = { cleanupOldLogs: jest.fn().mockReturnValue(cleanupGate) };
    const redis = buildRedis();
    const service = buildService(api, redis);
    const logger = { info: jest.fn(), error: jest.fn(), warning: jest.fn() };
    (service as unknown as { logger: any }).logger = logger;

    let timeoutCallback: (() => void) | undefined;
    const timeoutSpy = jest.spyOn(global, "setTimeout").mockImplementation(((
      cb: () => void,
    ): NodeJS.Timeout => {
      timeoutCallback = cb;
      return { unref: jest.fn() } as unknown as NodeJS.Timeout;
    }) as typeof setTimeout);
    const clearTimeoutSpy = jest
      .spyOn(global, "clearTimeout")
      .mockImplementation(() => {});

    await service.triggerApiLogCleanup();
    const destroying = service.onModuleDestroy();
    expect(timeoutSpy).toHaveBeenCalledWith(
      expect.any(Function),
      Defaults.TASK_SHUTDOWN_DRAIN_TIMEOUT_MS,
    );
    timeoutCallback?.();

    await expect(destroying).resolves.toBeUndefined();
    expect(logger.warning).toHaveBeenCalledWith(
      Messages.TASK_SHUTDOWN_DRAIN_TIMEOUT(
        Defaults.TASK_SHUTDOWN_DRAIN_TIMEOUT_MS,
      ),
    );
    expect(clearTimeoutSpy).toHaveBeenCalled();

    // 测试收尾释放后台任务，避免残留 Promise 继续持有测试桩
    finishCleanup(0);
    await service.onModuleDestroy();
  });
});
