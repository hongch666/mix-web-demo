import { BusinessException } from "src/common/exceptions";
import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { MongoToolsGrpcRegistrar } from "./mongoTools.grpc";
import type { MongoToolsService } from "./mongoTools.service";

function createRegistrar() {
  const service = {
    listCollections: jest.fn(),
    query: jest.fn(),
    aggregate: jest.fn(),
  };
  const registry = new GrpcHandlerRegistry();
  new MongoToolsGrpcRegistrar(
    service as unknown as MongoToolsService,
    registry,
  );
  return { service, registry };
}

describe("MongoToolsGrpcRegistrar", () => {
  it("ListMongodbCollections 返回集合列表", async () => {
    const { service, registry } = createRegistrar();
    const list = [{ name: "apilogs", document_count: 1, sample_fields: ["a"] }];
    service.listCollections.mockResolvedValue(list);
    await expect(
      registry.get("ListMongodbCollections")?.handler({}, undefined),
    ).resolves.toEqual(list);
  });

  it("QueryMongodb 透传过滤条件与 limit 并在缺省时使用默认值", async () => {
    const { service, registry } = createRegistrar();
    service.query.mockResolvedValue([{ _id: "d1" }]);
    const handler = registry.get("QueryMongodb")?.handler;

    await handler?.(
      {},
      { collection_name: "apilogs", filter: { action: "view" }, limit: 5 },
    );
    expect(service.query).toHaveBeenLastCalledWith(
      "apilogs",
      { action: "view" },
      5,
    );

    await handler?.({}, { collection_name: "apilogs" });
    expect(service.query).toHaveBeenLastCalledWith("apilogs", {}, 10);
  });

  it("AggregateMongodb 透传聚合管道与 limit 并在缺省时使用 20", async () => {
    const { service, registry } = createRegistrar();
    service.aggregate.mockResolvedValue([{ count: 2 }]);
    const handler = registry.get("AggregateMongodb")?.handler;
    const pipeline = [{ $match: { ok: 1 } }];

    await handler?.({}, { collection_name: "apilogs", pipeline, limit: 7 });
    expect(service.aggregate).toHaveBeenLastCalledWith("apilogs", pipeline, 7);

    await handler?.({}, { collection_name: "apilogs", pipeline });
    expect(service.aggregate).toHaveBeenLastCalledWith("apilogs", pipeline, 20);
  });

  it("非法 limit 触发 DTO 校验 400", async () => {
    const { service, registry } = createRegistrar();
    await expect(
      registry
        .get("QueryMongodb")
        ?.handler({}, { collection_name: "apilogs", limit: 100 }),
    ).rejects.toBeInstanceOf(BusinessException);
    expect(service.query).not.toHaveBeenCalled();
  });
});
