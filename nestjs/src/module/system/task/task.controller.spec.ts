import "reflect-metadata";
import { Reflector } from "@nestjs/core";
import { REQUIRE_ADMIN_KEY } from "src/framework/decorators";
import { TaskController } from "./task.controller";
import { TaskService } from "./task.service";

jest.mock("src/module/common/redis", () => ({
  RedisService: class {},
}));

describe("TaskController（管理员外部手动触发接口）", () => {
  it("两个手动触发方法委托 TaskService 对应方法并立即返回成功包装", async () => {
    const triggerApiLogCleanup = jest.fn().mockResolvedValue(undefined);
    const triggerOssCleanup = jest.fn().mockReturnValue(undefined);
    const taskService = {
      triggerApiLogCleanup,
      triggerOssCleanup,
    } as unknown as TaskService;
    const controller = new TaskController(taskService);

    const r1 = await controller.executeCleanupOldApiLogsTask();
    expect(triggerApiLogCleanup).toHaveBeenCalledTimes(1);
    expect(r1).toMatchObject({ code: 200, data: null });

    const r2 = await controller.executeOssCleanupTask();
    expect(triggerOssCleanup).toHaveBeenCalledTimes(1);
    expect(r2).toMatchObject({ code: 200, data: null });
  });

  it("两个手动触发方法均标注 @RequireAdmin 元数据", () => {
    const reflector = new Reflector();
    const keys = [
      "executeCleanupOldApiLogsTask",
      "executeOssCleanupTask",
    ] as const;
    for (const key of keys) {
      const desc = Object.getOwnPropertyDescriptor(
        TaskController.prototype,
        key,
      );
      const handler = desc?.value as
        | ((...args: never[]) => unknown)
        | undefined;
      expect(handler).toBeDefined();
      if (!handler) {
        throw new Error(`missing method ${key}`);
      }
      expect(reflector.get(REQUIRE_ADMIN_KEY, handler)).toBe(true);
    }
  });
});
