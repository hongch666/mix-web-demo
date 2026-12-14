/* eslint-disable @typescript-eslint/no-explicit-any */

jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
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

describe("TaskService", () => {
  // 验证日志清理锁竞争时跳过执行
  it("API 日志清理锁竞争时跳过", async () => {
    const api = { cleanupOldLogs: jest.fn() };
    const redis = {
      tryLock: jest.fn().mockResolvedValue(null),
      unlock: jest.fn(),
    };
    await buildService(api, redis).cleanupOldApiLogs();
    expect(api.cleanupOldLogs).not.toHaveBeenCalled();
    expect(redis.unlock).not.toHaveBeenCalled();
  });

  // 验证获取锁后执行日志清理并释放锁
  it("获取锁后执行 API 日志清理并释放锁", async () => {
    const api = { cleanupOldLogs: jest.fn().mockResolvedValue(2) };
    const redis = {
      tryLock: jest.fn().mockResolvedValue("lock"),
      unlock: jest.fn().mockResolvedValue(true),
    };
    await buildService(api, redis).cleanupOldApiLogs();
    expect(api.cleanupOldLogs).toHaveBeenCalled();
    expect(redis.unlock).toHaveBeenCalledWith(expect.any(String), "lock");
  });

  // 验证 OSS 清理默认 dry-run：调用清理服务时传入 true
  it("OSS 清理默认以 dry-run 执行", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = {
      tryLock: jest.fn().mockResolvedValue("lock"),
      unlock: jest.fn().mockResolvedValue(true),
    };
    const config = { get: jest.fn().mockReturnValue(true) };
    await buildService({}, redis, cleanup, config).cleanupOssObjects();
    expect(cleanup.cleanup).toHaveBeenCalledWith(true);
  });

  // 验证显式关闭 dry-run 后执行真实删除
  it("配置 dry-run=false 时执行真实删除", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = {
      tryLock: jest.fn().mockResolvedValue("lock"),
      unlock: jest.fn().mockResolvedValue(true),
    };
    const config = { get: jest.fn().mockReturnValue(false) };
    await buildService({}, redis, cleanup, config).cleanupOssObjects();
    expect(cleanup.cleanup).toHaveBeenCalledWith(false);
  });

  // 验证 OSS 清理锁竞争时不调用清理服务
  it("OSS 清理锁竞争时跳过", async () => {
    const cleanup = { cleanup: jest.fn() };
    const redis = {
      tryLock: jest.fn().mockResolvedValue(null),
      unlock: jest.fn(),
    };
    await buildService({}, redis, cleanup).cleanupOssObjects();
    expect(cleanup.cleanup).not.toHaveBeenCalled();
  });

  // 验证手动触发 API 日志清理不使用分布式锁，后台直接执行
  it("手动触发 API 日志清理不使用分布式锁", async () => {
    const api = { cleanupOldLogs: jest.fn().mockResolvedValue(1) };
    const redis = { tryLock: jest.fn(), unlock: jest.fn() };
    const service = buildService(api, redis);

    await service.triggerApiLogCleanup();
    await new Promise((resolve) => setImmediate(resolve));

    expect(api.cleanupOldLogs).toHaveBeenCalled();
    expect(redis.tryLock).not.toHaveBeenCalled();
    expect(redis.unlock).not.toHaveBeenCalled();
  });

  // 验证同一任务的手动触发排队等待前一个执行完成，不跳过也不并发
  it("手动触发同一任务按顺序等待前一个完成", async () => {
    let releaseFirst: () => void = () => undefined;
    let notifyStarted: () => void = () => undefined;
    const firstStarted = new Promise<void>((resolve) => {
      notifyStarted = resolve;
    });
    let callCount = 0;
    const api = {
      cleanupOldLogs: jest.fn().mockImplementation(() => {
        callCount += 1;
        if (callCount === 1) {
          notifyStarted();
          return new Promise<void>((resolve) => {
            releaseFirst = resolve;
          });
        }
        return Promise.resolve(1);
      }),
    };
    const redis = { tryLock: jest.fn(), unlock: jest.fn() };
    const service = buildService(api, redis);

    await service.triggerApiLogCleanup();
    await firstStarted;
    await service.triggerApiLogCleanup();
    await new Promise((resolve) => setImmediate(resolve));

    expect(api.cleanupOldLogs).toHaveBeenCalledTimes(1);

    releaseFirst();
    await new Promise((resolve) => setImmediate(resolve));

    expect(api.cleanupOldLogs).toHaveBeenCalledTimes(2);
    expect(redis.tryLock).not.toHaveBeenCalled();
  });

  // 验证手动触发 OSS 清理不走分布式锁
  it("手动触发 OSS 清理不使用分布式锁", async () => {
    const cleanup = { cleanup: jest.fn().mockResolvedValue(undefined) };
    const redis = { tryLock: jest.fn(), unlock: jest.fn() };
    const service = buildService({}, redis, cleanup);

    await service.triggerOssCleanup();
    await new Promise((resolve) => setImmediate(resolve));

    expect(cleanup.cleanup).toHaveBeenCalledWith(true);
    expect(redis.tryLock).not.toHaveBeenCalled();
    expect(redis.unlock).not.toHaveBeenCalled();
  });
});
