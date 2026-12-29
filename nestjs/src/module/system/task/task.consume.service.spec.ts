jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
import { TaskConsumerService } from "./task.consume.service";

describe("TaskConsumerService", () => {
  const taskService = { writeTaskRun: jest.fn().mockResolvedValue(undefined) };
  const logger = { error: jest.fn(), info: jest.fn(), warning: jest.fn() };
  const clsService = {
    run: jest.fn(async (fn: () => Promise<unknown>): Promise<unknown> => fn()),
  };

  const createService = (): TaskConsumerService =>
    new TaskConsumerService(
      taskService as never,
      logger as never,
      clsService as never,
    );

  afterEach(() => {
    jest.clearAllMocks();
  });

  it("解析驼峰消息并写入任务执行记录且建立 CLS 上下文", async () => {
    await createService().handleTaskMessage({
      service: "fastapi",
      taskName: "warehouse-sync",
      triggerType: "scheduled",
      status: "success",
      operatorId: null,
      startedAt: "2026-01-01T00:00:00.000Z",
      finishedAt: "2026-01-01T00:00:02.000Z",
      durationMs: 2000,
      detail: { event_count: 1 },
      traceId: "trace-1",
    });

    expect(clsService.run).toHaveBeenCalledTimes(1);
    expect(taskService.writeTaskRun).toHaveBeenCalledWith({
      service: "fastapi",
      taskName: "warehouse-sync",
      triggerType: "scheduled",
      status: "success",
      operatorId: null,
      startedAt: new Date("2026-01-01T00:00:00.000Z"),
      finishedAt: new Date("2026-01-01T00:00:02.000Z"),
      durationMs: 2000,
      errorMessage: null,
      detail: { event_count: 1 },
      traceId: "trace-1",
    });
  });

  it("兼容 JSON 字符串与下划线字段消息", async () => {
    await createService().handleTaskMessage(
      JSON.stringify({
        service: "spring",
        task_name: "token-cleanup",
        trigger_type: "manual",
        status: "failure",
        operator_id: 9,
        error_message: "redis down",
      }),
    );

    expect(taskService.writeTaskRun).toHaveBeenCalledWith(
      expect.objectContaining({
        service: "spring",
        taskName: "token-cleanup",
        triggerType: "manual",
        status: "failure",
        operatorId: 9,
        errorMessage: "redis down",
      }),
    );
  });

  it("缺少必填字段时忽略消息", async () => {
    await createService().handleTaskMessage({ service: "gozero" });

    expect(taskService.writeTaskRun).not.toHaveBeenCalled();
    expect(logger.warning).toHaveBeenCalled();
  });

  it("非法 JSON 消息只记录错误日志", async () => {
    await expect(
      createService().handleTaskMessage("{invalid"),
    ).resolves.toBeUndefined();
    expect(taskService.writeTaskRun).not.toHaveBeenCalled();
    expect(logger.error).toHaveBeenCalled();
  });
});
