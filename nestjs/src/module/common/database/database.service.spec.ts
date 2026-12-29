/* eslint-disable @typescript-eslint/no-explicit-any */
import { DataSource, Table } from "typeorm";
import type { EntityMetadata } from "typeorm";
import { LoggerService } from "src/module/common/logger";
import { DatabaseService } from "./database.service";

/**
 * 构造测试用的实体元数据，只保留建表判断用到的字段
 */
function buildMetadata(
  tablePath: string,
  tableType = "regular",
): EntityMetadata {
  return {
    tablePath,
    tableType,
    synchronize: true,
  } as unknown as EntityMetadata;
}

/**
 * 构造查询器替身，existing 内的表视为已存在
 */
function buildQueryRunner(existingTables: string[]): any {
  return {
    connect: jest.fn().mockResolvedValue(undefined),
    hasTable: jest
      .fn()
      .mockImplementation(async (tablePath: string) =>
        existingTables.includes(tablePath),
      ),
    createTable: jest.fn().mockResolvedValue(undefined),
    createIndices: jest.fn().mockResolvedValue(undefined),
    createForeignKeys: jest.fn().mockResolvedValue(undefined),
    release: jest.fn().mockResolvedValue(undefined),
  };
}

/**
 * 构造服务实例，数据源、Mongoose 连接与查询器都替换为替身
 */
function buildService(
  metadatas: EntityMetadata[],
  queryRunner: any,
  connection: any = { models: {} },
): { service: DatabaseService; loggerService: LoggerService } {
  const dataSource = {
    entityMetadatas: metadatas,
    driver: { database: "mix" },
    createQueryRunner: jest.fn().mockReturnValue(queryRunner),
  } as unknown as DataSource;
  const loggerService = {
    info: jest.fn(),
    error: jest.fn(),
  } as unknown as LoggerService;

  return {
    service: new DatabaseService(dataSource, connection, loggerService),
    loggerService,
  };
}

/**
 * 构造 Mongoose 连接替身，existingCollections 内的集合视为已存在
 */
function buildMongoConnection(existingCollections: string[]): any {
  const model = {
    collection: { collectionName: "apilogs" },
    createCollection: jest.fn().mockResolvedValue(undefined),
    createIndexes: jest.fn().mockResolvedValue([]),
  };

  return {
    models: { ApiLog: model },
    db: {
      listCollections: jest
        .fn()
        .mockImplementation((filter: { name: string }) => ({
          hasNext: jest
            .fn()
            .mockResolvedValue(existingCollections.includes(filter.name)),
        })),
    },
  };
}

/**
 * 构造建表 DDL 用的表结构替身，只保留被断言使用的字段
 */
function buildTable(): Table {
  return {
    name: "user_table_settings",
    indices: [],
    foreignKeys: [],
  } as unknown as Table;
}

describe("DatabaseService", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  // 表已存在时只做存在性检查，不执行任何 DDL，保证既有表结构不被改动
  it("表已存在时跳过建表", async () => {
    const createTable = jest.fn();
    const queryRunner = buildQueryRunner(["mix.user_table_settings"]);
    queryRunner.createTable = createTable;
    const { service } = buildService(
      [buildMetadata("mix.user_table_settings")],
      queryRunner,
    );

    await service.onApplicationBootstrap();

    expect(queryRunner.hasTable).toHaveBeenCalledWith(
      "mix.user_table_settings",
    );
    expect(createTable).not.toHaveBeenCalled();
    expect(queryRunner.release).toHaveBeenCalledTimes(1);
  });

  // 缺失表按实体元数据建表，索引与外键在建表之后统一补
  it("缺失表建表后补建索引与外键", async () => {
    const table = buildTable();
    const createTableSpy = jest.spyOn(Table, "create").mockReturnValue(table);
    const queryRunner = buildQueryRunner([]);
    const { service } = buildService(
      [buildMetadata("mix.user_table_settings")],
      queryRunner,
    );

    await service.onApplicationBootstrap();

    expect(createTableSpy).toHaveBeenCalledTimes(1);
    expect(queryRunner.createTable).toHaveBeenCalledWith(table, true, false);
    expect(queryRunner.createIndices).toHaveBeenCalledWith(
      table,
      table.indices,
    );
    expect(queryRunner.createForeignKeys).toHaveBeenCalledWith(
      table,
      table.foreignKeys,
    );
    expect(queryRunner.release).toHaveBeenCalledTimes(1);
  });

  // 视图等非普通表不参与建表流程
  it("非普通表实体不参与建表", async () => {
    const queryRunner = buildQueryRunner([]);
    const { service } = buildService(
      [buildMetadata("mix.v_user_stat", "view")],
      queryRunner,
    );

    await service.onApplicationBootstrap();

    expect(queryRunner.hasTable).not.toHaveBeenCalled();
    expect(queryRunner.createTable).not.toHaveBeenCalled();
  });

  // 建表失败时错误向外抛出阻止启动，查询器仍被释放
  it("建表失败时抛出并释放查询器", async () => {
    jest.spyOn(Table, "create").mockReturnValue(buildTable());
    const queryRunner = buildQueryRunner([]);
    queryRunner.createTable = jest
      .fn()
      .mockRejectedValue(new Error("DDL failed"));
    const { service } = buildService(
      [buildMetadata("mix.user_table_settings")],
      queryRunner,
    );

    await expect(service.onApplicationBootstrap()).rejects.toThrow(
      "DDL failed",
    );
    expect(queryRunner.release).toHaveBeenCalledTimes(1);
  });

  // 集合不存在时按 schema 建集合与索引，索引随集合首次创建一次建好
  it("缺失集合建集合后创建索引", async () => {
    const connection = buildMongoConnection([]);
    const { service } = buildService([], buildQueryRunner([]), connection);

    await service.onApplicationBootstrap();

    expect(connection.db.listCollections).toHaveBeenCalledWith(
      { name: "apilogs" },
      { nameOnly: true },
    );
    expect(connection.models.ApiLog.createCollection).toHaveBeenCalledTimes(1);
    expect(connection.models.ApiLog.createIndexes).toHaveBeenCalledTimes(1);
  });

  // 集合已存在时不动索引，索引变更由人工 DDL 维护
  it("集合已存在时不创建集合与索引", async () => {
    const connection = buildMongoConnection(["apilogs"]);
    const { service } = buildService([], buildQueryRunner([]), connection);

    await service.onApplicationBootstrap();

    expect(connection.models.ApiLog.createCollection).not.toHaveBeenCalled();
    expect(connection.models.ApiLog.createIndexes).not.toHaveBeenCalled();
  });

  // 多实例并发建同一张表时重复索引/外键按错误码忽略，不按错误文案判断
  it("MySQL 重复索引与外键错误码被忽略且非重复错误向上抛出", async () => {
    jest.spyOn(Table, "create").mockReturnValue(buildTable());
    const queryRunner = buildQueryRunner([]);
    queryRunner.createIndices.mockRejectedValueOnce({
      errno: 1061,
      code: "ER_DUP_KEYNAME",
      message: "Duplicate key name",
    });
    queryRunner.createForeignKeys.mockRejectedValueOnce({
      driverError: { errno: 1826, code: "ER_FK_DUPLICATE_KEY" },
    });
    const { service } = buildService(
      [buildMetadata("mix.user_table_settings")],
      queryRunner,
    );

    await expect(service.onApplicationBootstrap()).resolves.toBeUndefined();
    expect(queryRunner.createForeignKeys).toHaveBeenCalledTimes(1);
    expect(queryRunner.release).toHaveBeenCalledTimes(1);

    // 错误文案包含 Duplicate 但错误码不是重复码时必须继续抛出
    const failingRunner = buildQueryRunner([]);
    failingRunner.createIndices.mockRejectedValueOnce({
      code: "ER_SOME_OTHER_ERROR",
      message: "Duplicate something in message text",
    });
    const failing = buildService(
      [buildMetadata("mix.user_table_settings")],
      failingRunner,
    ).service;
    await expect(failing.onApplicationBootstrap()).rejects.toMatchObject({
      code: "ER_SOME_OTHER_ERROR",
    });
    expect(failingRunner.release).toHaveBeenCalledTimes(1);
  });

  // Mongo 集合与索引并发已存在按错误码容错，其他真实错误向上抛出
  it("Mongo 错误码 48 与索引冲突容错且其他错误抛出", async () => {
    const connection = buildMongoConnection([]);
    connection.models.ApiLog.createCollection.mockRejectedValueOnce({
      code: 48,
      codeName: "NamespaceExists",
      message: "some message",
    });
    const { service } = buildService([], buildQueryRunner([]), connection);

    await expect(service.onApplicationBootstrap()).resolves.toBeUndefined();
    expect(connection.models.ApiLog.createIndexes).toHaveBeenCalledTimes(1);

    const conflictConn = buildMongoConnection([]);
    conflictConn.models.ApiLog.createIndexes.mockRejectedValueOnce({
      code: 85,
    });
    const conflictService = buildService(
      [],
      buildQueryRunner([]),
      conflictConn,
    ).service;
    await expect(
      conflictService.onApplicationBootstrap(),
    ).resolves.toBeUndefined();

    const realErrorConn = buildMongoConnection([]);
    realErrorConn.models.ApiLog.createCollection.mockRejectedValueOnce({
      code: 13,
      message: "Unauthorized",
    });
    const realErrorService = buildService(
      [],
      buildQueryRunner([]),
      realErrorConn,
    ).service;
    await expect(
      realErrorService.onApplicationBootstrap(),
    ).rejects.toMatchObject({ code: 13 });
  });
});
