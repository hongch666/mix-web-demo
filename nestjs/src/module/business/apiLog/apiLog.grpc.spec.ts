import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { ApiLogGrpcRegistrar } from "./apiLog.grpc";
import type { ApiLogService } from "./apiLog.service";

function createRegistrar() {
  const service = {
    findByCursor: jest.fn(),
    getApiAverageResponseTime: jest.fn(),
    getCalledCount: jest.fn(),
  };
  const registry = new GrpcHandlerRegistry();
  new ApiLogGrpcRegistrar(service as unknown as ApiLogService, registry);
  return { service, registry };
}

describe("ApiLogGrpcRegistrar", () => {
  it("SyncApiLogs 透传游标与 limit 并支持空游标与默认分页上限", async () => {
    const { service, registry } = createRegistrar();
    const page = { list: [{ mongo_id: "a1" }], next_cursor: "next" };
    service.findByCursor.mockResolvedValue(page);
    const registration = registry.get(
      "SyncApiLogs",
      "nestjs.log.LogInternalService",
    );
    expect(registration).toBeDefined();
    expect(registration?.requiredServiceName).toBeUndefined();

    await expect(
      registration?.handler({ cursor: "cur", limit: "25" }, undefined),
    ).resolves.toEqual(page);
    expect(service.findByCursor).toHaveBeenLastCalledWith("cur", 25);

    await registration?.handler({ cursor: "" }, undefined);
    expect(service.findByCursor).toHaveBeenLastCalledWith(null, 1000);

    await registration?.handler({ cursor: "cur", limit: 0 }, undefined);
    expect(service.findByCursor).toHaveBeenLastCalledWith("cur", 1000);
  });

  it("GetApiAverageSpeed 与 GetCalledCount 透传服务返回值", async () => {
    const { service, registry } = createRegistrar();
    const speed = [{ api_path: "/a", avg_response_time: 12 }];
    const counts = [{ api_path: "/a", call_count: 3 }];
    service.getApiAverageResponseTime.mockResolvedValue(speed);
    service.getCalledCount.mockResolvedValue(counts);

    await expect(
      registry.get("GetApiAverageSpeed")?.handler({}, undefined),
    ).resolves.toEqual(speed);
    await expect(
      registry.get("GetCalledCount")?.handler({}, undefined),
    ).resolves.toEqual(counts);
    expect(service.getApiAverageResponseTime).toHaveBeenCalledTimes(1);
    expect(service.getCalledCount).toHaveBeenCalledTimes(1);
  });
});
