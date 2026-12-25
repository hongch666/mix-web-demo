import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { LogDeletionGrpcRegistrar } from "./logDeletion.grpc";
import type { LogDeletionService } from "./logDeletion.service";

describe("LogDeletionGrpcRegistrar", () => {
  it("SyncLogDeletions 透传游标与 limit 并处理空游标与默认分页", async () => {
    const logDeletionService = {
      findByCursor: jest
        .fn()
        .mockResolvedValue({ list: [], next_cursor: "n2" }),
    };
    const registry = new GrpcHandlerRegistry();
    new LogDeletionGrpcRegistrar(
      logDeletionService as unknown as LogDeletionService,
      registry,
    );
    const handler = registry.get(
      "SyncLogDeletions",
      "nestjs.log.LogInternalService",
    )?.handler;
    expect(handler).toBeDefined();

    await expect(
      handler?.({ cursor: "c1", limit: "30" }, undefined),
    ).resolves.toEqual({ list: [], next_cursor: "n2" });
    expect(logDeletionService.findByCursor).toHaveBeenLastCalledWith("c1", 30);

    await handler?.({ cursor: "" }, undefined);
    expect(logDeletionService.findByCursor).toHaveBeenLastCalledWith(
      null,
      1000,
    );

    await handler?.({ limit: 0 }, undefined);
    expect(logDeletionService.findByCursor).toHaveBeenLastCalledWith(
      null,
      1000,
    );
  });
});
