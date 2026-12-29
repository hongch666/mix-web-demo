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

  // 验证缺少操作类型的文章日志消息不会入库
  it("验证缺少操作类型的消息被忽略", async () => {
    const insertMany = jest.fn();
    const { service } = createService(insertMany);
    await service.handleArticleLog({ content: { title: "文章" } });
    await service.flushPendingLogs();
    expect(insertMany).not.toHaveBeenCalled();
  });

  // 定时 flush 与 MQ 消费均通过 CLS.run 建立异步上下文
  it("定时刷新与消息消费均建立 CLS 上下文", async () => {
    const insertMany = jest.fn().mockResolvedValue(undefined);
    const { service, clsService } = createService(insertMany);
    await service.handleArticleLog({
      action: ArticleAction.VIEW,
      content: { title: "文章" },
    });
    await service.flushPendingLogs();

    expect(clsService.run).toHaveBeenCalledTimes(2);
    expect(insertMany).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({ action: ArticleAction.VIEW }),
      ]),
    );
  });
});
