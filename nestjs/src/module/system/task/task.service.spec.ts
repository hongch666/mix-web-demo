/* eslint-disable @typescript-eslint/no-explicit-any */

jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
import { Defaults, RedisKeys } from "src/common/constants";
import { TaskService } from "./task.service";

/**
 * 构造 TaskService 测试实例，新增 OSS 清理与配置依赖均用桩替换
 */
function buildService(
  api: any,
  redis: any,
  ossCleanup: any = { cleanup: jest.fn() },
  config: any = { get: jest.fn().mockReturnValue(true) },
): TaskService {
  return new TaskService(
    api,
    redis,
    { info: jest.fn(), error: jest.fn(), warning: jest.fn() } as any,
    ossCleanup,
    config,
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
  };
}

describe("TaskService", () => {
  // 验证日志清理锁竞争时跳过执行
  it("API 日志清理锁竞争时跳过", async () => {
    const api = { cleanupOldLogs: jest.fn() };
    const redis = buildRedis(false);
    await buildService(api, redis).cleanupOldApiLogs();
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
      expect.objectContaining({ wait: false }),
    );
  });

  // 验证 OSS 清理默认 dry-run：调用清理服务时传入 true
  it("OSS 清理默认以 dry-run 执行", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = buildRedis();
    const config = { get: jest.fn().mockReturnValue(true) };
    await buildService({}, redis, cleanup, config).cleanupOssObjects();
    expect(cleanup.cleanup).toHaveBeenCalledWith(true);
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
      expect.objectContaining({ wait: false }),
    );
  });

  // 验证手动触发 API 日志清理通过 Redis 分布式锁串行并释放锁
  it("手动触发 API 日志清理使用等待式 Redis 分布式锁", async () => {
    const api = { cleanupOldLogs: jest.fn().mockResolvedValue(1) };
    const redis = buildRedis();
    const service = buildService(api, redis);

    await service.triggerApiLogCleanup();
    await new Promise((resolve) => setImmediate(resolve));

    expect(api.cleanupOldLogs).toHaveBeenCalled();
    expect(redis.runWithLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_API_LOG_CLEANUP,
      Defaults.LOCK_TASK_API_LOG_CLEANUP_EXPIRE,
      expect.any(Function),
      expect.objectContaining({
        wait: true,
        retryIntervalMs: Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
      }),
    );
  });

  // 验证手动触发 OSS 清理通过 Redis 分布式锁串行并释放锁
  it("手动触发 OSS 清理使用等待式 Redis 分布式锁", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = buildRedis();
    const service = buildService({}, redis, cleanup);

    await service.triggerOssCleanup();
    await new Promise((resolve) => setImmediate(resolve));

    expect(cleanup.cleanup).toHaveBeenCalledWith(true);
    expect(redis.runWithLock).toHaveBeenCalledWith(
      RedisKeys.LOCK_TASK_OSS_CLEANUP,
      Defaults.LOCK_TASK_OSS_CLEANUP_EXPIRE,
      expect.any(Function),
      expect.objectContaining({
        wait: true,
        retryIntervalMs: Defaults.LOCK_TASK_WAIT_INTERVAL_MS,
      }),
    );
  });
});
