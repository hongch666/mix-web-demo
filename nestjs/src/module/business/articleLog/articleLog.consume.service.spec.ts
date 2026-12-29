import { Nack } from "@golevelup/nestjs-rabbitmq";
import { ArticleAction } from "./dto/articleLog.dto";
import { LogConsumerService } from "./articleLog.consume.service";

describe("LogConsumerService", () => {
  /**
   * 构造使用 CLS 替身的服务实例
   */
  function createService(insertMany: jest.Mock): {
    service: LogConsumerService;
    clsService: { run: jest.Mock };
  } {
    const clsService = {
      run: jest.fn(
        async (fn: () => Promise<unknown>): Promise<unknown> => fn(),
      ),
    };
    const service = new LogConsumerService(
      { insertMany } as never,
      { info: jest.fn(), error: jest.fn(), warning: jest.fn() } as never,
      clsService as never,
    );
    return { service, clsService };
  }

  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 验证缺少操作类型的文章日志消息不会入库
  it("验证缺少操作类型的消息被忽略", async () => {
    const insertMany = jest.fn();
    const { service } = createService(insertMany);
    await expect(
      service.handleArticleLog({ content: { title: "文章" } }),
    ).resolves.toBeUndefined();
    await service.flushPendingLogs();
    expect(insertMany).not.toHaveBeenCalled();
  });

  // 有效消息只有在批次落库成功后才完成消费回调
  it("有效消息等待落库成功后才返回确认", async () => {
    const insertMany = jest.fn().mockResolvedValue(undefined);
    const { service, clsService } = createService(insertMany);

    const consuming = service.handleArticleLog({
      action: ArticleAction.VIEW,
      content: { title: "文章" },
    });
    await service.flushPendingLogs();

    await expect(consuming).resolves.toBeUndefined();
    expect(clsService.run).toHaveBeenCalledTimes(2);
    expect(insertMany).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({ action: ArticleAction.VIEW }),
      ]),
    );
  });

  // 落库重试耗尽后返回 Nack(requeue=true)，避免已 ack 但内存缓冲丢失消息
  it("落库失败时不确认消息而返回 Nack 重投", async () => {
    const insertMany = jest.fn().mockRejectedValue(new Error("mongo down"));
    const { service } = createService(insertMany);

    const consuming = service.handleArticleLog({
      action: ArticleAction.VIEW,
      content: { title: "文章" },
    });
    for (let attempt = 0; attempt < 3; attempt += 1) {
      await service.flushPendingLogs();
    }

    const outcome = await consuming;
    expect(outcome).toBeInstanceOf(Nack);
    expect((outcome as Nack).requeue).toBe(true);
  });

  // 停机缓冲 flush 失败时对应在途消息返回 Nack 重投而非静默丢弃
  it("停机 flush 失败时在途消息返回 Nack 重投", async () => {
    const insertMany = jest.fn().mockRejectedValue(new Error("mongo down"));
    const { service } = createService(insertMany);

    const consuming = service.handleArticleLog({
      action: ArticleAction.VIEW,
      content: { title: "文章" },
    });
    await service.onApplicationShutdown();

    const outcome = await consuming;
    expect(outcome).toBeInstanceOf(Nack);
    expect((outcome as Nack).requeue).toBe(true);
  });
});
