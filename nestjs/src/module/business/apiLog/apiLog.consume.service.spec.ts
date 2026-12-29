import { Nack } from "@golevelup/nestjs-rabbitmq";
import { ApiLogConsumerService } from "./apiLog.consume.service";

describe("ApiLogConsumerService", () => {
  /**
   * 构造使用 CLS 替身的服务实例
   */
  function createService(insertMany: jest.Mock): {
    service: ApiLogConsumerService;
    clsService: { run: jest.Mock };
  } {
    const clsService = {
      run: jest.fn(
        async (fn: () => Promise<unknown>): Promise<unknown> => fn(),
      ),
    };
    const service = new ApiLogConsumerService(
      { insertMany } as never,
      { info: jest.fn(), error: jest.fn(), warning: jest.fn() } as never,
      clsService as never,
    );
    return { service, clsService };
  }

  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 验证无效接口日志消息不会写入数据库
  it("验证无效消息被忽略", async () => {
    const insertMany = jest.fn();
    const { service } = createService(insertMany);
    await expect(service.handleApiLog({ userId: 1 })).resolves.toBeUndefined();
    await service.flushPendingLogs();
    expect(insertMany).not.toHaveBeenCalled();
  });

  // 有效消息只有在批次落库成功后才完成消费回调（才触发 MQ ack）
  it("有效消息等待落库成功后才返回确认", async () => {
    const insertMany = jest.fn().mockResolvedValue(undefined);
    const { service, clsService } = createService(insertMany);

    const consuming = service.handleApiLog({
      userId: 1,
      apiPath: "/articles",
      apiMethod: "GET",
    });
    await service.flushPendingLogs();

    await expect(consuming).resolves.toBeUndefined();
    expect(clsService.run).toHaveBeenCalledTimes(2);
    expect(insertMany).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({ apiPath: "/articles", apiMethod: "GET" }),
      ]),
    );
  });

  // 落库连续失败达到重试上限时不 ack，而是返回 Nack(requeue=true) 让 RabbitMQ 重投
  it("批次落库重试耗尽失败时返回 Nack 重投而不是确认消息", async () => {
    const insertMany = jest
      .fn()
      .mockRejectedValue(new Error("mongo unavailable"));
    const { service } = createService(insertMany);

    const consuming = service.handleApiLog({
      apiPath: "/articles",
      apiMethod: "POST",
    });
    for (let attempt = 0; attempt < 3; attempt += 1) {
      await service.flushPendingLogs();
    }

    const outcome = await consuming;
    expect(outcome).toBeInstanceOf(Nack);
    expect((outcome as Nack).requeue).toBe(true);
    expect(insertMany).toHaveBeenCalledTimes(3);
  });

  // 停机 flush 会把缓冲中的消息落库并确认，停机后的新消息不落内存队列而是返回 Nack
  it("停机排空缓冲后新到消息返回 Nack 重投", async () => {
    const insertMany = jest.fn().mockResolvedValue(undefined);
    const { service } = createService(insertMany);

    const beforeShutdown = service.handleApiLog({
      apiPath: "/a",
      apiMethod: "GET",
    });
    await service.onModuleDestroy();
    await expect(beforeShutdown).resolves.toBeUndefined();
    expect(insertMany).toHaveBeenCalledTimes(1);

    await service.onApplicationShutdown();
    const afterShutdown = await service.handleApiLog({
      apiPath: "/b",
      apiMethod: "GET",
    });
    expect(afterShutdown).toBeInstanceOf(Nack);
    expect((afterShutdown as Nack).requeue).toBe(true);
    expect(insertMany).toHaveBeenCalledTimes(1);
  });

  // 非法 JSON 等不可重投恢复的毒丸消息记录后确认忽略，避免无限重投
  it("非法 JSON 消息记录错误后确认忽略", async () => {
    const insertMany = jest.fn().mockResolvedValue(undefined);
    const { service } = createService(insertMany);

    await expect(service.handleApiLog("{broken")).resolves.toBeUndefined();
    expect(insertMany).not.toHaveBeenCalled();
  });
});
