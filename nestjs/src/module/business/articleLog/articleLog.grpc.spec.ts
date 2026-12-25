import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { ArticleLogGrpcRegistrar } from "./articleLog.grpc";
import type { ArticleLogService } from "./articleLog.service";

function createRegistrar() {
  const service = {
    findByCursor: jest.fn(),
    getSearchHistory: jest.fn(),
    getViewDistribution: jest.fn(),
    getSearchKeywords: jest.fn(),
  };
  const registry = new GrpcHandlerRegistry();
  new ArticleLogGrpcRegistrar(
    service as unknown as ArticleLogService,
    registry,
  );
  return { service, registry };
}

describe("ArticleLogGrpcRegistrar", () => {
  it("SyncArticleLogs 按游标查询并回退空游标与默认 limit", async () => {
    const { service, registry } = createRegistrar();
    const page = { list: [], next_cursor: "" };
    service.findByCursor.mockResolvedValue(page);
    const handler = registry.get(
      "SyncArticleLogs",
      "nestjs.log.LogInternalService",
    )?.handler;
    expect(handler).toBeDefined();

    await expect(
      handler?.({ cursor: "abc", limit: "10" }, undefined),
    ).resolves.toEqual(page);
    expect(service.findByCursor).toHaveBeenLastCalledWith("abc", 10);

    await handler?.({ cursor: "" }, undefined);
    expect(service.findByCursor).toHaveBeenLastCalledWith(null, 1000);

    await handler?.({}, undefined);
    expect(service.findByCursor).toHaveBeenLastCalledWith(null, 1000);
  });

  it("GetSearchHistory 与 GetArticleViewDistribution 兼容 snake_case 与 camelCase 的 user_id", async () => {
    const { service, registry } = createRegistrar();
    service.getSearchHistory.mockResolvedValue(["go", "nest"]);
    service.getViewDistribution.mockResolvedValue({
      total_views: 5,
      articles: [],
    });

    await expect(
      registry.get("GetSearchHistory")?.handler({ user_id: "12" }, undefined),
    ).resolves.toEqual({ keywords: ["go", "nest"] });
    expect(service.getSearchHistory).toHaveBeenLastCalledWith(12);

    await registry
      .get("GetSearchHistory")
      ?.handler({ userId: "15" }, undefined);
    expect(service.getSearchHistory).toHaveBeenLastCalledWith(15);

    await registry
      .get("GetArticleViewDistribution")
      ?.handler({ user_id: "18" }, undefined);
    expect(service.getViewDistribution).toHaveBeenLastCalledWith(18);

    await registry
      .get("GetArticleViewDistribution")
      ?.handler({ userId: "19" }, undefined);
    expect(service.getViewDistribution).toHaveBeenLastCalledWith(19);
  });

  it("GetSearchKeywords 直接返回服务聚合结果", async () => {
    const { service, registry } = createRegistrar();
    const rows = [{ keyword: "grpc", count: 4 }];
    service.getSearchKeywords.mockResolvedValue(rows);
    await expect(
      registry.get("GetSearchKeywords")?.handler({}, undefined),
    ).resolves.toEqual(rows);
  });
});
