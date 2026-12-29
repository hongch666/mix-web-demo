import { BatchBuffer } from "./batchBuffer";

describe("BatchBuffer", () => {
  const createLogger = () => ({
    info: jest.fn(),
    warning: jest.fn(),
    error: jest.fn(),
    debug: jest.fn(),
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const logger = createLogger();
    const flushed: number[][] = [];
    const buffer = new BatchBuffer<number>(
      "numbers",
      { batchSize: 2, maxBufferSize: 10 },
      async (batch) => {
        flushed.push(batch);
      },
      logger as never,
    );

    buffer.enqueue(1);
    buffer.enqueue(2);
    await new Promise<void>((resolve) => setImmediate(resolve));

    expect(flushed).toEqual([[1, 2]]);
    expect(buffer.size).toBe(0);
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const logger = createLogger();
    const flushed: string[][] = [];
    let attempts = 0;
    const buffer = new BatchBuffer<string>(
      "events",
      // Verify the expected behavior of this unit test
      { batchSize: 10, maxBufferSize: 10, maxRetries: 1 },
      async (batch) => {
        attempts += 1;
        if (attempts === 1) throw new Error("temporary failure");
        flushed.push(batch);
      },
      logger as never,
    );

    buffer.enqueue("first");
    await buffer.flush();
    expect(logger.error).toHaveBeenCalled();
    expect(buffer.size).toBe(0);

    buffer.enqueue("second");
    await buffer.shutdown();
    expect(flushed).toEqual([["second"]]);
    expect(buffer.size).toBe(0);

    buffer.enqueue("discarded");
    expect(buffer.size).toBe(0);
    expect(logger.warning).toHaveBeenCalled();
  });

  it("enqueueConfirmed 在批次实际落库成功后才 resolve", async () => {
    const logger = createLogger();
    let releaseInsert!: () => void;
    const insertGate = new Promise<void>((resolve): void => {
      releaseInsert = resolve;
    });
    let confirmSettled = false;
    const buffer = new BatchBuffer<number>(
      "confirmed",
      { batchSize: 10, maxBufferSize: 100 },
      async (): Promise<void> => {
        await insertGate;
      },
      logger as never,
    );

    const confirmed = buffer.enqueueConfirmed(1).then(() => {
      confirmSettled = true;
    });
    const flushing = buffer.flush();
    await Promise.resolve();
    expect(confirmSettled).toBe(false);

    releaseInsert();
    await flushing;
    await confirmed;
    expect(confirmSettled).toBe(true);
  });

  it("enqueueConfirmed 首刷失败后重试成功时 resolve", async () => {
    const logger = createLogger();
    let attempts = 0;
    const buffer = new BatchBuffer<string>(
      "retry-confirm",
      { batchSize: 10, maxBufferSize: 100, maxRetries: 3 },
      async (): Promise<void> => {
        attempts += 1;
        if (attempts === 1) {
          throw new Error("temporary db error");
        }
      },
      logger as never,
    );

    const confirmed = buffer.enqueueConfirmed("a");
    await buffer.flush();
    await buffer.flush();
    await expect(confirmed).resolves.toBeUndefined();
    expect(attempts).toBe(2);
  });

  it("enqueueConfirmed 重试耗尽丢弃时 reject 且不遗留悬挂 Promise", async () => {
    const logger = createLogger();
    const buffer = new BatchBuffer<string>(
      "drop-confirm",
      { batchSize: 10, maxBufferSize: 100, maxRetries: 2 },
      async (): Promise<void> => {
        throw new Error("mongo unavailable");
      },
      logger as never,
    );

    const outcome = buffer.enqueueConfirmed("lost-check").then(
      (): null => null,
      (error: unknown): unknown => error,
    );
    await buffer.flush();
    await buffer.flush();
    const failure = await outcome;
    expect(failure).toBeInstanceOf(Error);
    expect((failure as Error).message).toBe("mongo unavailable");
    expect(buffer.size).toBe(0);
  });

  it("shutdown 时落库失败 reject 等待者，关闭后再 enqueueConfirmed 立即 reject", async () => {
    const logger = createLogger();
    const buffer = new BatchBuffer<number>(
      "shutdown-confirm",
      { batchSize: 10, maxBufferSize: 100 },
      async (): Promise<void> => {
        throw new Error("write failed");
      },
      logger as never,
    );

    const outcome = buffer.enqueueConfirmed(9).then(
      (): null => null,
      (error: unknown): unknown => error,
    );
    await buffer.shutdown();
    const failure = await outcome;
    expect(failure).toBeInstanceOf(Error);
    expect((failure as Error).message).toBe("write failed");

    await expect(buffer.enqueueConfirmed(10)).rejects.toThrow();
  });
});
