import { Messages, MongoTools } from "src/common/constants";
import { MongoToolsService } from "./mongoTools.service";

interface FakeMongoConnection {
  connection: never;
  aggregate: jest.Mock;
}

/** 构造只暴露 db.collection().aggregate().toArray() 的假连接 */
function createFakeConnection(result: unknown[] = []): FakeMongoConnection {
  const aggregate = jest.fn().mockReturnValue({
    toArray: jest.fn().mockResolvedValue(result),
  });
  const connection = {
    db: { collection: jest.fn().mockReturnValue({ aggregate }) },
  };
  return { connection: connection as never, aggregate };
}

describe("MongoToolsService", () => {
  // 验证不在白名单中的集合会被拒绝查询
  it("验证非法集合名称被拒绝", async () => {
    const service = new MongoToolsService({} as never);
    await expect(service.query("not_allowed", {}, 10)).rejects.toThrow();
  });

  // 验证聚合查询同样受 collection 白名单约束
  it("验证聚合查询拒绝非白名单集合", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(
      service.aggregate("not_allowed", [{ $count: "total" }], 10),
    ).rejects.toThrow(Messages.MONGO_COLLECTION_NOT_ALLOWED_MSG("not_allowed"));
  });

  // 验证管道末尾缺少 $limit 时由服务端追加，避免聚合结果无限膨胀
  it("验证聚合管道自动追加结果条数上限", async () => {
    const { connection, aggregate } = createFakeConnection([
      { _id: "a", count: 2 },
    ]);
    const service = new MongoToolsService(connection);

    const result = await service.aggregate(
      "apilogs",
      [{ $group: { _id: "$path", count: { $sum: 1 } } }],
      20,
    );

    expect(result).toEqual([{ _id: "a", count: 2 }]);
    expect(aggregate).toHaveBeenCalledWith(
      [{ $group: { _id: "$path", count: { $sum: 1 } } }, { $limit: 20 }],
      {
        allowDiskUse: false,
        maxTimeMS: MongoTools.AGGREGATE_MAX_TIME_MS,
      },
    );
  });

  // 验证管道自带的 $limit 会被收紧到本次请求上限
  it("验证聚合管道自带的 $limit 被收紧", async () => {
    const { connection, aggregate } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await service.aggregate("apilogs", [{ $limit: 500 }], 10);

    expect(aggregate).toHaveBeenCalledWith([{ $limit: 10 }], {
      allowDiskUse: false,
      maxTimeMS: MongoTools.AGGREGATE_MAX_TIME_MS,
    });
  });

  // 验证阶段白名单之外的阶段被拒绝
  it("验证未开放的聚合阶段被拒绝", async () => {
    const { connection, aggregate } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(
      service.aggregate(
        "apilogs",
        [
          {
            $lookup: {
              from: "articlelogs",
              localField: "id",
              foreignField: "id",
              as: "x",
            },
          },
        ],
        10,
      ),
    ).rejects.toThrow(
      Messages.MONGO_AGGREGATE_STAGE_NOT_ALLOWED_MSG(1, "$lookup"),
    );
    expect(aggregate).not.toHaveBeenCalled();
  });

  // 验证单个阶段包含多个操作符时被拒绝
  it("验证多操作符阶段被拒绝", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(
      service.aggregate("apilogs", [{ $match: {}, $limit: 5 }], 10),
    ).rejects.toThrow(
      Messages.MONGO_AGGREGATE_STAGE_NOT_ALLOWED_MSG(1, "$match"),
    );
  });

  // 验证危险操作符即使藏在聚合阶段内部也会被拒绝
  it("验证聚合阶段内的危险操作符被拒绝", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(
      service.aggregate(
        "apilogs",
        [{ $match: { $expr: { $gt: ["$response_time", 200] } } }],
        10,
      ),
    ).rejects.toThrow(Messages.MONGO_FORBIDDEN_OPERATOR_MSG("$expr"));
  });

  // 验证聚合结果中的 ObjectId 被转换为可序列化字符串
  it("验证聚合结果中的 ObjectId 被序列化", async () => {
    const objectId = {
      _bsontype: "ObjectId",
      toString: () => "507f1f77bcf86cd799439011",
    };
    const { connection } = createFakeConnection([{ _id: objectId }]);
    const service = new MongoToolsService(connection);

    const result = await service.aggregate("apilogs", [{ $limit: 1 }], 10);

    expect(result).toEqual([{ _id: "507f1f77bcf86cd799439011" }]);
  });
});

/**
 * 构造带 listCollections 与统计方法的假连接
 */
function createListConnection(): {
  connection: never;
  findOne: jest.Mock;
  countDocuments: jest.Mock;
  listCollections: jest.Mock;
} {
  const findOne = jest.fn();
  const countDocuments = jest.fn().mockResolvedValue(3);
  const collection = jest.fn(() => ({
    countDocuments,
    findOne,
    find: jest.fn(),
    aggregate: jest.fn(),
  }));
  const listCollections = jest.fn().mockReturnValue({
    toArray: jest
      .fn()
      .mockResolvedValue([{ name: "apilogs" }, { name: "users" }]),
  });
  const connection = {
    db: { listCollections, collection },
  };
  return {
    connection: connection as never,
    findOne,
    countDocuments,
    listCollections,
  };
}

/**
 * 构造带 find 链式方法的假连接
 */
function createFindConnection(docs: unknown[]): {
  connection: never;
  find: jest.Mock;
  aggregate: jest.Mock;
} {
  const find = jest.fn().mockReturnValue({
    limit: jest.fn().mockReturnValue({
      toArray: jest.fn().mockResolvedValue(docs),
    }),
  });
  const aggregate = jest.fn().mockReturnValue({
    toArray: jest.fn().mockResolvedValue(docs),
  });
  const connection = {
    db: { collection: jest.fn().mockReturnValue({ find, aggregate }) },
  };
  return { connection: connection as never, find, aggregate };
}

describe("MongoToolsService 列表与查询", () => {
  // 验证仅返回白名单集合且采样字段最多取前 10 个
  it("listCollections 过滤白名单并返回基本信息", async () => {
    const { connection, findOne, countDocuments, listCollections } =
      createListConnection();
    findOne.mockResolvedValueOnce({
      _id: 1,
      path: "/a",
      userId: 2,
    });
    const service = new MongoToolsService(connection);

    const result = await service.listCollections();

    expect(listCollections).toHaveBeenCalled();
    expect(countDocuments).toHaveBeenCalledWith({});
    expect(findOne).toHaveBeenCalledWith({});
    expect(result).toEqual([
      {
        name: "apilogs",
        document_count: 3,
        sample_fields: ["_id", "path", "userId"],
      },
    ]);
  });

  // 验证空集合采样为空字段列表
  it("listCollections 集合为空时采样字段为空数组", async () => {
    const { connection, findOne } = createListConnection();
    findOne.mockResolvedValueOnce(null);
    const service = new MongoToolsService(connection);

    const result = await service.listCollections();

    expect(result[0]!.sample_fields).toEqual([]);
  });

  // 验证查询成功并对 BSON 特殊类型递归序列化
  it("query 递归序列化 BSON 类型", async () => {
    const objectId = {
      _bsontype: "ObjectId",
      toString: () => "507f1f77bcf86cd799439011",
    };
    const { connection, find } = createFindConnection([
      {
        _id: objectId,
        createdAt: new Date("2026-01-01T00:00:00.000Z"),
        raw: Buffer.from("hi"),
        list: [new Date("2026-01-02T00:00:00.000Z"), null, 1],
        nested: { value: undefined, flag: true },
        count: 3,
      },
    ]);
    const service = new MongoToolsService(connection);

    const result = await service.query("apilogs", { userId: 1 }, 5);

    expect(find).toHaveBeenCalledWith({ userId: 1 });
    expect(result).toEqual([
      {
        _id: "507f1f77bcf86cd799439011",
        createdAt: "2026-01-01T00:00:00.000Z",
        raw: Buffer.from("hi").toString("base64"),
        list: ["2026-01-02T00:00:00.000Z", null, 1],
        nested: { flag: true },
        count: 3,
      },
    ]);
  });

  // 验证过滤条件为空时按空对象查询
  it("query 过滤条件为空时按空对象查询", async () => {
    const { connection, find } = createFindConnection([]);
    const service = new MongoToolsService(connection);

    await service.query("apilogs", null as never, 5);

    expect(find).toHaveBeenCalledWith({});
  });

  // 验证嵌套数组中的危险操作符被拒绝
  it("query 拒绝嵌套数组中的危险操作符", async () => {
    const { connection } = createFindConnection([]);
    const service = new MongoToolsService(connection);

    await expect(
      service.query("apilogs", { $or: [{ $where: "1" }] }, 5),
    ).rejects.toThrow(Messages.MONGO_FORBIDDEN_OPERATOR_MSG("$where"));
  });
});

describe("MongoToolsService 聚合参数校验", () => {
  // 验证空管道与非数组管道被拒绝
  it("空管道与非数组管道被拒绝", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(service.aggregate("apilogs", [], 10)).rejects.toThrow(
      Messages.MONGO_AGGREGATE_PIPELINE_EMPTY,
    );
    await expect(
      service.aggregate("apilogs", null as never, 10),
    ).rejects.toThrow(Messages.MONGO_AGGREGATE_PIPELINE_EMPTY);
  });

  // 验证超过阶段上限的管道被拒绝
  it("超过阶段上限的管道被拒绝", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);
    const pipeline = Array.from(
      { length: MongoTools.MAX_PIPELINE_STAGES + 1 },
      () => ({ $match: {} }),
    );

    await expect(service.aggregate("apilogs", pipeline, 10)).rejects.toThrow(
      Messages.MONGO_AGGREGATE_PIPELINE_TOO_LONG_MSG(
        MongoTools.MAX_PIPELINE_STAGES,
      ),
    );
  });

  // 验证非法形状的阶段被拒绝
  it.each([
    ["null 阶段", null],
    ["数组阶段", []],
    ["字符串阶段", "match"],
    ["未定义阶段", undefined],
  ])("%s 被拒绝", async (_name, stage) => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(
      service.aggregate("apilogs", [stage as never], 10),
    ).rejects.toThrow(/聚合管道/);
  });

  // 验证空对象阶段按未知阶段名拒绝
  it("空对象阶段按 unknown 拒绝", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(service.aggregate("apilogs", [{}], 10)).rejects.toThrow(
      Messages.MONGO_AGGREGATE_STAGE_NOT_ALLOWED_MSG(1, "unknown"),
    );
  });

  // 验证循环引用阶段序列化失败时仍能给出错误
  it("循环引用阶段仍能拒绝", async () => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);
    const circular: Record<string, unknown> = {};
    circular.self = circular;

    await expect(service.aggregate("apilogs", [circular], 10)).rejects.toThrow(
      /聚合管道/,
    );
  });

  // 验证各阶段值类型校验
  it.each([
    ["$limit 非数字", { $limit: "10" }, "$limit"],
    ["$limit 非有限数", { $limit: Number.POSITIVE_INFINITY }, "$limit"],
    ["$count 非字符串", { $count: 1 }, "$count"],
    ["$count 空字符串", { $count: "  " }, "$count"],
    ["$group 缺少 _id", { $group: { total: { $sum: 1 } } }, "$group"],
    ["$group 为数组", { $group: [] }, "$group"],
    ["$unwind 空字符串", { $unwind: "" }, "$unwind"],
    ["$unwind 缺少 path", { $unwind: { includeArrayIndex: "i" } }, "$unwind"],
    ["$match 为数组", { $match: [] }, "$match"],
    ["$match 为 null", { $match: null }, "$match"],
  ])("%s 被拒绝", async (_name, stage, stageName) => {
    const { connection } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await expect(
      service.aggregate("apilogs", [stage as never], 10),
    ).rejects.toThrow(
      Messages.MONGO_AGGREGATE_STAGE_VALUE_INVALID_MSG(stageName),
    );
  });

  // 验证合法阶段类型通过并按规则收敛 limit
  it("合法阶段通过并收敛 limit", async () => {
    const { connection, aggregate } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await service.aggregate(
      "apilogs",
      [
        { $match: { action: "view" } },
        { $group: { _id: "$articleId", total: { $sum: 1 } } },
        { $count: "total" },
        { $unwind: "$tags" },
        { $unwind: { path: "$authors" } },
        { $limit: 0 },
      ],
      500,
    );

    expect(aggregate).toHaveBeenCalledWith(
      [
        { $match: { action: "view" } },
        { $group: { _id: "$articleId", total: { $sum: 1 } } },
        { $count: "total" },
        { $unwind: "$tags" },
        { $unwind: { path: "$authors" } },
        { $limit: 1 },
      ],
      {
        allowDiskUse: false,
        maxTimeMS: MongoTools.AGGREGATE_MAX_TIME_MS,
      },
    );
  });

  // 验证 safeLimit 下限为 1 上限为最大文档数
  it("safeLimit 收敛到上下限", async () => {
    const { connection, aggregate } = createFakeConnection();
    const service = new MongoToolsService(connection);

    await service.aggregate("apilogs", [{ $sort: { createdAt: -1 } }], 0);
    await service.aggregate("apilogs", [{ $sort: { createdAt: -1 } }], 999);

    expect(aggregate.mock.calls[0][0]).toEqual([
      { $sort: { createdAt: -1 } },
      { $limit: 1 },
    ]);
    expect(aggregate.mock.calls[1][0]).toEqual([
      { $sort: { createdAt: -1 } },
      { $limit: MongoTools.MAX_AGGREGATE_DOCS },
    ]);
  });

  // 验证 $limit 解析非有限数时抛出参数错误
  it("resolveStageLimit 非有限数抛出参数错误", () => {
    const service = new MongoToolsService({} as never);

    expect(() =>
      (
        service as unknown as {
          resolveStageLimit: (stageValue: unknown, safeLimit: number) => number;
        }
      ).resolveStageLimit("abc", 10),
    ).toThrow(Messages.MONGO_AGGREGATE_STAGE_VALUE_INVALID_MSG("$limit"));
  });

  // 验证日志删除墓碑集合已纳入白名单并可查询
  it("query 允许查询 logdeletions 墓碑集合", async () => {
    const { connection, find } = createFindConnection([
      { _id: "1", logType: "api", eventId: "e1" },
    ]);
    const service = new MongoToolsService(connection);

    const result = await service.query("logdeletions", { logType: "api" }, 5);

    expect(find).toHaveBeenCalledWith({ logType: "api" });
    expect(result).toEqual([{ _id: "1", logType: "api", eventId: "e1" }]);
  });
});
