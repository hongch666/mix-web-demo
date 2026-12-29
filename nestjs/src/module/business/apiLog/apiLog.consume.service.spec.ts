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

  // 验证无效接口日志消息不会写入数据库
  it("验证无效消息被忽略", async () => {
    const insertMany = jest.fn();
    const { service } = createService(insertMany);
    await service.handleApiLog({ userId: 1 });
    await service.flushPendingLogs();
    expect(insertMany).not.toHaveBeenCalled();
  });

  // 定时 flush 与 MQ 消费均通过 CLS.run 建立异步上下文
  it("定时刷新与消息消费均建立 CLS 上下文", async () => {
    const insertMany = jest.fn().mockResolvedValue(undefined);
    const { service, clsService } = createService(insertMany);
    await service.handleApiLog({
      userId: 1,
      apiPath: "/articles",
      apiMethod: "GET",
    });
    await service.flushPendingLogs();

    expect(clsService.run).toHaveBeenCalledTimes(2);
    expect(insertMany).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({ apiPath: "/articles", apiMethod: "GET" }),
      ]),
    );
  });
});
