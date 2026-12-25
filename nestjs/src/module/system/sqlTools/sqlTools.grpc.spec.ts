import { BusinessException } from "src/common/exceptions";
import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { SqlToolsGrpcRegistrar } from "./sqlTools.grpc";
import type { SqlToolsService } from "./sqlTools.service";

describe("SqlToolsGrpcRegistrar", () => {
  it("GetSqlTables 把空 table 归一为 undefined 并透传非空表名", async () => {
    const sqlToolsService = {
      getTables: jest.fn().mockResolvedValue([{ table: "users" }]),
      executeQuery: jest.fn(),
    };
    const registry = new GrpcHandlerRegistry();
    new SqlToolsGrpcRegistrar(
      sqlToolsService as unknown as SqlToolsService,
      registry,
    );
    const handler = registry.get(
      "GetSqlTables",
      "nestjs.tool.ToolInternalService",
    )?.handler;

    await handler?.({ table: "users" }, undefined);
    expect(sqlToolsService.getTables).toHaveBeenLastCalledWith("users");

    await handler?.({ table: "" }, undefined);
    expect(sqlToolsService.getTables).toHaveBeenLastCalledWith(undefined);

    await handler?.({}, undefined);
    expect(sqlToolsService.getTables).toHaveBeenLastCalledWith(undefined);
  });

  it("ExecuteSqlQuery 透传 SQL 与 params，缺省 params 用空对象并在非法时拒绝", async () => {
    const sqlToolsService = {
      getTables: jest.fn(),
      executeQuery: jest
        .fn()
        .mockResolvedValue({ columns: [], rows: [], rowCount: 0 }),
    };
    const registry = new GrpcHandlerRegistry();
    new SqlToolsGrpcRegistrar(
      sqlToolsService as unknown as SqlToolsService,
      registry,
    );
    const handler = registry.get("ExecuteSqlQuery")?.handler;

    await expect(
      handler?.(
        {},
        { query: "SELECT * FROM users WHERE id = :id", params: { id: 7 } },
      ),
    ).resolves.toEqual({ columns: [], rows: [], rowCount: 0 });
    expect(sqlToolsService.executeQuery).toHaveBeenLastCalledWith(
      "SELECT * FROM users WHERE id = :id",
      { id: 7 },
    );

    await handler?.({}, { query: "SELECT 1" });
    expect(sqlToolsService.executeQuery).toHaveBeenLastCalledWith(
      "SELECT 1",
      {},
    );

    await expect(handler?.({}, { query: "" })).rejects.toBeInstanceOf(
      BusinessException,
    );
  });
});
