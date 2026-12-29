/* eslint-disable @typescript-eslint/no-explicit-any */

jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
import { Defaults, Messages } from "src/common/constants";
import { RedisService } from "./redis.service";

/**
 * 连续让出固定轮数的微任务以等待内部 Promise 链结算，不使用任何真实时间等待
 */
async function flushChain(): Promise<void> {
  for (let index = 0; index < 10; index += 1) {
    await Promise.resolve();
  }
}

describe("RedisService", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const service = new RedisService(null);
    await expect(service.tryLock("key", 10)).resolves.toBeNull();
    await expect(service.unlock("key", "value")).resolves.toBe(true);
    expect(service.getClient()).toBeNull();
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const redis = { set: jest.fn().mockResolvedValue("OK") } as any;
    const value = await new RedisService(redis).tryLock("key", 10);
    expect(value).toEqual(expect.any(String));
    expect(redis.set).toHaveBeenCalledWith(
      "key",
      expect.any(String),
      "EX",
      10,
      "NX",
    );
  });

  // 未配置 Redis 时可用性为 false，且缓存读写与发布均为静默降级
  it("未配置 Redis 时封装方法静默降级", async () => {
    const service = new RedisService(null);

    expect(service.isAvailable()).toBe(false);
    await expect(service.getValue("cache:k")).resolves.toBeNull();
    await expect(service.setValue("cache:k", "v", 60)).resolves.toBeUndefined();
    await expect(service.deleteKeys(["cache:k"])).resolves.toBeUndefined();
    await expect(
      service.publish("channel", "message"),
    ).resolves.toBeUndefined();
    expect(service.subscribe("channel", jest.fn(), jest.fn())).toBeNull();
  });

  // 读取字符串值应直接透传 key，返回原始字符串
  it("getValue 透传 key 并返回原始字符串", async () => {
    const redis = { get: jest.fn().mockResolvedValue("payload") } as any;

    await expect(new RedisService(redis).getValue("cache:k")).resolves.toBe(
      "payload",
    );
    expect(redis.get).toHaveBeenCalledWith("cache:k");
  });

  // 写入字符串值时统一附加 EX 过期时间
  it("setValue 按秒设置 EX 过期时间", async () => {
    const redis = { set: jest.fn().mockResolvedValue("OK") } as any;

    await new RedisService(redis).setValue("cache:k", "payload", 300);

    expect(redis.set).toHaveBeenCalledWith("cache:k", "payload", "EX", 300);
  });

  // 批量删除应一次提交全部 key，空列表不发起命令
  it("deleteKeys 一次提交全部 key 且空列表跳过", async () => {
    const redis = { del: jest.fn().mockResolvedValue(2) } as any;
    const service = new RedisService(redis);

    await service.deleteKeys(["cache:a", "cache:b"]);
    await service.deleteKeys([]);

    expect(redis.del).toHaveBeenCalledTimes(1);
    expect(redis.del).toHaveBeenCalledWith("cache:a", "cache:b");
  });

  // 发布消息应透传频道与消息正文
  it("publish 透传频道与消息正文", async () => {
    const redis = { publish: jest.fn().mockResolvedValue(1) } as any;

    await new RedisService(redis).publish("cache:invalidate", '["k"]');

    expect(redis.publish).toHaveBeenCalledWith("cache:invalidate", '["k"]');
  });

  // 订阅应使用独立 duplicate 客户端并可通过句柄释放
  it("subscribe 使用独立客户端订阅并可通过句柄释放", async () => {
    const subscriber = {
      on: jest.fn(),
      subscribe: jest.fn().mockResolvedValue(1),
      quit: jest.fn().mockResolvedValue("OK"),
    };
    const redis = { duplicate: jest.fn(() => subscriber) } as any;
    const handler = jest.fn();
    const onError = jest.fn();

    const subscription = new RedisService(redis).subscribe(
      "channel",
      handler,
      onError,
    );

    expect(subscription).not.toBeNull();
    expect(redis.duplicate).toHaveBeenCalledTimes(1);
    expect(subscriber.on).toHaveBeenCalledWith("message", handler);
    expect(subscriber.subscribe).toHaveBeenCalledWith("channel");

    await subscription?.close();
    expect(subscriber.quit).toHaveBeenCalledTimes(1);
  });

  // 订阅命令异步失败时通过 onError 回调交给调用方记录日志
  it("subscribe 订阅失败时调用 onError 回调", async () => {
    const subscriber = {
      on: jest.fn(),
      subscribe: jest.fn().mockRejectedValue(new Error("boom")),
      quit: jest.fn(),
    };
    const redis = { duplicate: jest.fn(() => subscriber) } as any;
    const onError = jest.fn();

    new RedisService(redis).subscribe("channel", jest.fn(), onError);
    await new Promise<void>((resolve): void => {
      setImmediate(resolve);
    });

    expect(onError).toHaveBeenCalledTimes(1);
  });

  // Redis 未配置时等待式获取锁直接返回 null，避免无限等待
  it("未配置 Redis 时 acquireLock 返回 null", async () => {
    const service = new RedisService(null);

    await expect(service.acquireLock("key", 10, 0)).resolves.toBeNull();
  });

  // 等待式获取锁在锁被占用时重试，获取后执行任务并释放
  it("runWithLock 等待锁释放后执行任务并释放", async () => {
    const redis = {
      set: jest.fn().mockResolvedValueOnce(null).mockResolvedValueOnce("OK"),
      eval: jest.fn().mockResolvedValue(1),
    } as any;
    const service = new RedisService(redis);
    const task = jest.fn().mockResolvedValue(undefined);
    const onLocked = jest.fn();
    const onSkipped = jest.fn();
    const onReleased = jest.fn();

    const result = await service.runWithLock("key", 10, task, {
      wait: true,
      retryIntervalMs: 0,
      onLocked,
      onSkipped,
      onReleased,
    });

    expect(redis.set).toHaveBeenCalledTimes(2);
    expect(task).toHaveBeenCalledTimes(1);
    expect(onSkipped).not.toHaveBeenCalled();
    expect(onLocked).toHaveBeenCalledTimes(1);
    expect(onReleased).toHaveBeenCalledWith(true);
    expect(result).toEqual({ acquired: true, released: true });
  });

  // 不等待模式锁被占用时直接跳过，不执行任务
  it("runWithLock 不等待模式锁竞争时跳过", async () => {
    const redis = {
      set: jest.fn().mockResolvedValue(null),
      eval: jest.fn(),
    } as any;
    const service = new RedisService(redis);
    const task = jest.fn();
    const onSkipped = jest.fn();

    const result = await service.runWithLock("key", 10, task, {
      wait: false,
      onSkipped,
    });

    expect(task).not.toHaveBeenCalled();
    expect(onSkipped).toHaveBeenCalledTimes(1);
    expect(result).toEqual({ acquired: false, released: null });
  });

  // 等待式获取锁在超过最大等待时间后返回 null，不留下无限轮询
  it("acquireLock 超过 maxWaitMs 后返回 null 并停止重试", async () => {
    const redis = {
      set: jest.fn().mockResolvedValue(null),
    } as any;
    const service = new RedisService(redis);
    let now = 0;
    jest.spyOn(Date, "now").mockImplementation(() => {
      const current = now;
      now += 5;
      return current;
    });
    const timeoutSpy = jest.spyOn(global, "setTimeout").mockImplementation(((
      cb: () => void,
    ): NodeJS.Timeout => {
      cb();
      return {} as NodeJS.Timeout;
    }) as typeof setTimeout);

    const result = await service.acquireLock("key", 10, 2, 12);

    expect(result).toBeNull();
    expect(redis.set.mock.calls.length).toBeGreaterThan(0);
    expect(redis.set.mock.calls.length).toBeLessThan(10);
    expect(timeoutSpy).toHaveBeenCalled();
  });

  // maxWaitMs 省略时使用默认上限而不是 while(true) 无限循环
  it("acquireLock 省略 maxWaitMs 时使用默认上限超时返回 null", async () => {
    const redis = {
      set: jest.fn().mockResolvedValue(null),
    } as any;
    const service = new RedisService(redis);
    jest
      .spyOn(Date, "now")
      .mockReturnValueOnce(0)
      .mockReturnValue(Defaults.LOCK_DEFAULT_MAX_WAIT_MS + 1);
    const timeoutSpy = jest.spyOn(global, "setTimeout").mockImplementation(((
      cb: () => void,
    ): NodeJS.Timeout => {
      cb();
      return {} as NodeJS.Timeout;
    }) as typeof setTimeout);

    await expect(service.acquireLock("key", 10, 5)).resolves.toBeNull();

    expect(redis.set).toHaveBeenCalledTimes(1);
    expect(timeoutSpy).not.toHaveBeenCalled();
  });

  // 带 maxWaitMs 的 runWithLock 超时后触发 onSkipped、不执行任务
  it("runWithLock 带 maxWaitMs 超时后跳过任务", async () => {
    const redis = {
      set: jest.fn().mockResolvedValue(null),
      eval: jest.fn(),
    } as any;
    const service = new RedisService(redis);
    const task = jest.fn();
    const onSkipped = jest.fn();

    const result = await service.runWithLock("key", 10, task, {
      wait: true,
      retryIntervalMs: 2,
      maxWaitMs: 12,
      onSkipped,
    });

    expect(result).toEqual({ acquired: false, released: null });
    expect(task).not.toHaveBeenCalled();
    expect(onSkipped).toHaveBeenCalledTimes(1);
  });

  // 续期脚本仅对锁持有者生效
  it("extendLock 使用 Lua 脚本按持有者原子续期", async () => {
    const redis = {
      eval: jest.fn().mockResolvedValueOnce(1).mockResolvedValueOnce(0),
    } as any;
    const service = new RedisService(redis);

    await expect(service.extendLock("key", "owner", 60)).resolves.toBe(true);
    await expect(service.extendLock("key", "other", 60)).resolves.toBe(false);
    expect(redis.eval).toHaveBeenCalledWith(
      expect.stringContaining("expire"),
      1,
      "key",
      "owner",
      60,
    );
  });

  // 心跳续期通过手动触发定时器回调验证续期与清理，慢续期未完成时不重叠发起新续期
  it("withLockHeartbeat 手动触发定时器续期且不重叠慢续期", async () => {
    let resolveSlowRenew!: (value: number) => void;
    const slowRenew = new Promise<number>((resolve): void => {
      resolveSlowRenew = resolve;
    });
    const redis = {
      eval: jest.fn().mockReturnValueOnce(slowRenew).mockResolvedValue(1),
    } as any;
    const logger = { warning: jest.fn(), error: jest.fn() };
    const service = new RedisService(redis, logger as any);
    const intervals: Array<() => void> = [];
    const setIntervalSpy = jest
      .spyOn(global, "setInterval")
      .mockImplementation(((cb: () => void): NodeJS.Timeout => {
        intervals.push(cb);
        return { unref: jest.fn() } as unknown as NodeJS.Timeout;
      }) as typeof setInterval);
    const clearIntervalSpy = jest
      .spyOn(global, "clearInterval")
      .mockImplementation(() => {});

    let resolveTask!: (value: string) => void;
    const taskGate = new Promise<string>((resolve): void => {
      resolveTask = resolve;
    });
    const running = service.withLockHeartbeat(
      "key",
      "owner",
      60,
      () => taskGate,
      100,
    );

    intervals[0]?.();
    intervals[0]?.();
    expect(redis.eval).toHaveBeenCalledTimes(1);

    resolveSlowRenew(1);
    await flushChain();

    // 第一次慢续期完成后再次触发心跳应发起第二次续期
    intervals[0]?.();
    expect(redis.eval).toHaveBeenCalledTimes(2);

    resolveTask("done");
    await expect(running).resolves.toBe("done");
    expect(clearIntervalSpy).toHaveBeenCalled();
    expect(setIntervalSpy).toHaveBeenCalledTimes(1);
    expect(logger.warning).not.toHaveBeenCalled();

    intervals[0]?.();
    expect(redis.eval).toHaveBeenCalledTimes(2);
  });

  // 续期返回 false（锁过期或易主）时记录告警、停止后续续期并在任务完成后抛锁丢失错误
  it("withLockHeartbeat 续期返回 false 时任务完成后抛锁丢失错误", async () => {
    const redis = {
      eval: jest.fn().mockResolvedValue(0),
    } as any;
    const logger = { warning: jest.fn(), error: jest.fn() };
    const service = new RedisService(redis, logger as any);
    const intervals: Array<() => void> = [];
    jest.spyOn(global, "setInterval").mockImplementation(((cb: () => void) => {
      intervals.push(cb);
      return { unref: jest.fn() } as unknown as NodeJS.Timeout;
    }) as unknown as typeof setInterval);
    const clearIntervalSpy = jest
      .spyOn(global, "clearInterval")
      .mockImplementation(() => {});

    let resolveTask!: (value: string) => void;
    const taskGate = new Promise<string>((resolve): void => {
      resolveTask = resolve;
    });
    const running = service.withLockHeartbeat(
      "lock:lost",
      "owner",
      60,
      () => taskGate,
      100,
    );
    const failurePromise = running.then(
      (): string | null => null,
      (error: unknown): string =>
        error instanceof Error ? error.message : String(error),
    );

    intervals[0]?.();
    await flushChain();
    // 锁丢失后再次触发心跳不再发起续期
    intervals[0]?.();
    expect(redis.eval).toHaveBeenCalledTimes(1);

    resolveTask("task-finished");
    await expect(failurePromise).resolves.toBe(
      Messages.REDIS_LOCK_LOST("lock:lost"),
    );
    expect(logger.warning).toHaveBeenCalled();
    expect(clearIntervalSpy).toHaveBeenCalled();
  });

  // 续期抛错时标记锁丢失，若任务自身也失败则优先抛出任务原始异常
  it("withLockHeartbeat 续期抛错时不掩盖任务原始异常", async () => {
    const redis = {
      eval: jest.fn().mockRejectedValue(new Error("redis timeout")),
    } as any;
    const logger = { warning: jest.fn(), error: jest.fn() };
    const service = new RedisService(redis, logger as any);
    const intervals: Array<() => void> = [];
    jest.spyOn(global, "setInterval").mockImplementation(((cb: () => void) => {
      intervals.push(cb);
      return { unref: jest.fn() } as unknown as NodeJS.Timeout;
    }) as unknown as typeof setInterval);

    let rejectTask!: (error: Error) => void;
    const taskGate = new Promise<string>((_resolve, reject): void => {
      rejectTask = reject;
    });
    const running = service.withLockHeartbeat(
      "lock:err",
      "owner",
      60,
      () => taskGate,
      100,
    );
    const failurePromise = running.then(
      (): string | null => null,
      (error: unknown): string =>
        error instanceof Error ? error.message : String(error),
    );

    intervals[0]?.();
    await flushChain();
    rejectTask(new Error("critical write failed"));
    await expect(failurePromise).resolves.toBe("critical write failed");
    expect(logger.warning).toHaveBeenCalled();
  });

  // runWithLock 开启 heartbeat 时手动触发续期并在 unlock 前停止心跳
  it("runWithLock 开启 heartbeat 后自动续期并释放锁", async () => {
    const redis = {
      set: jest.fn().mockResolvedValue("OK"),
      eval: jest.fn().mockResolvedValue(1),
    } as any;
    const service = new RedisService(redis);
    const intervals: Array<() => void> = [];
    jest.spyOn(global, "setInterval").mockImplementation(((cb: () => void) => {
      intervals.push(cb);
      return { unref: jest.fn() } as unknown as NodeJS.Timeout;
    }) as unknown as typeof setInterval);
    jest.spyOn(global, "clearInterval").mockImplementation(() => {});

    const result = await service.runWithLock(
      "key",
      60,
      async (): Promise<void> => {
        intervals[0]?.();
        await flushChain();
      },
      { wait: false, heartbeat: true, heartbeatIntervalMs: 5 },
    );

    expect(result).toEqual({ acquired: true, released: true });
    expect(
      redis.eval.mock.calls.some((call: unknown[]) =>
        String(call[0]).includes("expire"),
      ),
    ).toBe(true);
    expect(
      redis.eval.mock.calls.some((call: unknown[]) =>
        String(call[0]).includes('redis.call("get"'),
      ),
    ).toBe(true);
  });

  // runWithLock 释放锁异常时捕获记录日志，不掩盖任务自身抛出的原始错误
  it("runWithLock unlock 异常被捕获且不掩盖任务原始异常", async () => {
    const redis = {
      set: jest.fn().mockResolvedValue("OK"),
      eval: jest.fn().mockRejectedValue(new Error("unlock down")),
    } as any;
    const logger = { warning: jest.fn(), error: jest.fn() };
    const service = new RedisService(redis, logger as any);

    await expect(
      service.runWithLock(
        "key",
        60,
        async (): Promise<void> => {
          throw new Error("biz failed");
        },
        { wait: false },
      ),
    ).rejects.toThrow("biz failed");

    const onReleased = jest.fn();
    await expect(
      service.runWithLock("key", 60, async (): Promise<void> => {}, {
        wait: false,
        onReleased,
      }),
    ).resolves.toEqual({ acquired: true, released: null });
    expect(onReleased).toHaveBeenCalledWith(false);
    expect(logger.error).toHaveBeenCalled();
  });
});
