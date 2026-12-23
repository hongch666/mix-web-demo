import { Types } from "mongoose";
import { Defaults } from "src/common/constants";
import { encodeCreatedAtCursor } from "src/common/utils";
import { ApiLogService } from "./apiLog.service";

/**
 * 构造带链式查询方法的模型替身
 * @param result exec 返回的结果
 */
function createQueryChain(result: unknown): Record<string, unknown> {
  const chain: Record<string, unknown> = {};
  for (const method of ["sort", "limit", "lean", "skip", "hint", "select"]) {
    chain[method] = jest.fn(() => chain);
  }
  chain.exec = jest.fn().mockResolvedValue(result);
  return chain;
}

/**
 * 构造 API 日志服务与模型替身
 */
function createService(): {
  service: ApiLogService;
  apiLogModel: {
    insertMany: jest.Mock;
    findById: jest.Mock;
    findByIdAndDelete: jest.Mock;
    find: jest.Mock;
    deleteMany: jest.Mock;
    countDocuments: jest.Mock;
    estimatedDocumentCount: jest.Mock;
    aggregate: jest.Mock;
  };
  logDeletion: { recordDeletions: jest.Mock };
} {
  const apiLogModel = {
    insertMany: jest.fn().mockResolvedValue(undefined),
    findById: jest.fn(),
    findByIdAndDelete: jest.fn(),
    find: jest.fn(),
    deleteMany: jest.fn(),
    countDocuments: jest.fn(),
    estimatedDocumentCount: jest.fn(),
    aggregate: jest.fn(),
  };
  const logDeletion = {
    recordDeletions: jest.fn().mockResolvedValue(undefined),
  };
  const service = new ApiLogService(apiLogModel as never, logDeletion as never);
  return { service, apiLogModel, logDeletion };
}

describe("ApiLogService.insertMany", () => {
  // 验证空数组直接返回不写库
  it("空数组不调用 insertMany", async () => {
    const { service, apiLogModel } = createService();

    await service.insertMany([]);

    expect(apiLogModel.insertMany).not.toHaveBeenCalled();
  });

  // 验证写入前补齐小写路径副本并以 ordered:false 批量写入
  it("写入前补齐 apiPathLower 并以 ordered:false 写入", async () => {
    const { service, apiLogModel } = createService();

    await service.insertMany([{ apiPath: "/Users/Login" }] as never);

    expect(apiLogModel.insertMany).toHaveBeenCalledWith(
      [{ apiPath: "/Users/Login", apiPathLower: "/users/login" }],
      { ordered: false },
    );
  });
});

describe("ApiLogService.removeById", () => {
  // 验证记录不存在时抛出 404 且不写墓碑
  it("记录不存在时抛出 404", async () => {
    const { service, apiLogModel, logDeletion } = createService();
    apiLogModel.findById.mockReturnValue(createQueryChain(null));

    await expect(service.removeById("missing")).rejects.toMatchObject({
      status: 404,
    });
    expect(logDeletion.recordDeletions).not.toHaveBeenCalled();
  });

  // 验证存在时先记录墓碑再删除
  it("存在时先记录墓碑再删除", async () => {
    const { service, apiLogModel, logDeletion } = createService();
    const createdAt = new Date("2026-01-01T00:00:00.000Z");
    apiLogModel.findById.mockReturnValue(
      createQueryChain({ id: "log-1", createdAt }),
    );
    apiLogModel.findByIdAndDelete.mockReturnValue(createQueryChain(undefined));

    await service.removeById("log-1");

    expect(logDeletion.recordDeletions).toHaveBeenCalledWith("api", [
      { id: "log-1", createdAt },
    ]);
    expect(apiLogModel.findByIdAndDelete).toHaveBeenCalledWith("log-1");
  });
});

describe("ApiLogService.removeByIds", () => {
  // 验证存在缺失 ID 时抛出 404 且不删除
  it("存在缺失 ID 时抛出 404", async () => {
    const { service, apiLogModel, logDeletion } = createService();
    apiLogModel.find.mockReturnValue(
      createQueryChain([{ id: "log-1", createdAt: new Date() }]),
    );

    await expect(service.removeByIds(["log-1", "log-2"])).rejects.toMatchObject(
      {
        status: 404,
      },
    );
    expect(logDeletion.recordDeletions).not.toHaveBeenCalled();
  });

  // 验证全部存在时记录墓碑并批量删除
  it("全部存在时记录墓碑并批量删除", async () => {
    const { service, apiLogModel, logDeletion } = createService();
    const createdAt = new Date("2026-01-01T00:00:00.000Z");
    apiLogModel.find.mockReturnValue(
      createQueryChain([{ id: "log-1", createdAt }]),
    );
    apiLogModel.deleteMany.mockReturnValue(
      createQueryChain({ deletedCount: 1 }),
    );

    await service.removeByIds(["log-1"]);

    expect(logDeletion.recordDeletions).toHaveBeenCalledWith("api", [
      { id: "log-1", createdAt },
    ]);
    expect(apiLogModel.deleteMany).toHaveBeenCalledWith({
      _id: { $in: ["log-1"] },
    });
  });
});

describe("ApiLogService.findByFilter", () => {
  // 验证无过滤条件时使用 estimatedDocumentCount 并映射列表字段
  it("无过滤条件时映射列表字段", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: "a",
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          queryParams: {},
          pathParams: {},
          requestBody: {},
          responseTime: 12,
          createdAt: new Date("2026-01-01T00:00:00.000Z"),
          updatedAt: new Date("2026-01-02T00:00:00.000Z"),
        },
        {
          _id: "b",
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          queryParams: {},
          pathParams: {},
          requestBody: {},
          responseTime: 12,
          createdAt: null,
          updatedAt: null,
        },
      ]),
    );
    apiLogModel.estimatedDocumentCount.mockReturnValue(createQueryChain(2));

    const result = await service.findByFilter({} as never);

    expect(apiLogModel.estimatedDocumentCount).toHaveBeenCalled();
    expect(apiLogModel.countDocuments).not.toHaveBeenCalled();
    expect(result.total).toBe(2);
    expect(result.nextCursor).toBeNull();
    expect(result.list[0]).toMatchObject({
      userId: 1,
      username: "alice",
      apiDescription: "查询",
      apiPath: "/users",
      apiMethod: "GET",
      responseTime: 12,
      createdAt: "2026-01-01 08:00:00",
      updatedAt: "2026-01-02 08:00:00",
    });
    expect(result.list[1]).toMatchObject({
      createdAt: undefined,
      updatedAt: undefined,
    });
  });

  // 验证全部过滤条件生效且路径小写转义后作为锚定前缀正则
  it("全部过滤条件构建查询并锚定转义路径正则", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValue(createQueryChain([]));
    apiLogModel.countDocuments.mockReturnValue(createQueryChain(0));

    const result = await service.findByFilter({
      userId: "7",
      username: "alice",
      apiDescription: "登录",
      apiPath: "/Users/a.b",
      apiMethod: "POST",
      startTime: "2026-01-01 00:00:00",
      endTime: "2026-01-02 00:00:00",
      page: "1",
      size: "10",
    } as never);

    expect(result).toEqual({ total: 0, list: [], nextCursor: null });
    const filters = apiLogModel.countDocuments.mock.calls[0][0];
    expect(filters).toMatchObject({
      userId: 7,
      username: { $regex: "alice", $options: "i" },
      apiDescription: { $regex: "登录", $options: "i" },
      apiPathLower: { $regex: "^/users/a\\.b" },
      apiMethod: "POST",
    });
    expect(filters.createdAt.$gte).toBeInstanceOf(Date);
    expect(filters.createdAt.$lte).toBeInstanceOf(Date);
  });

  // 验证只有开始时间时仅写入 $gte 条件
  it("仅开始时间时只写入 $gte", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValue(createQueryChain([]));
    apiLogModel.countDocuments.mockReturnValue(createQueryChain(0));

    await service.findByFilter({
      startTime: "2026-01-01 00:00:00",
    } as never);

    const filters = apiLogModel.countDocuments.mock.calls[0][0];
    expect(filters.createdAt.$gte).toBeInstanceOf(Date);
    expect(filters.createdAt.$lte).toBeUndefined();
  });

  // 验证带游标时走 seek 查询且满页生成下一页游标
  it("带游标查询时返回下一页游标", async () => {
    const { service, apiLogModel } = createService();
    const cursor = encodeCreatedAtCursor(
      new Date("2026-01-01T00:00:00.000Z"),
      new Types.ObjectId(),
    );
    apiLogModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: new Types.ObjectId(),
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          queryParams: {},
          pathParams: {},
          requestBody: {},
          responseTime: 1,
          createdAt: new Date("2026-01-01T00:00:00.000Z"),
        },
      ]),
    );
    apiLogModel.countDocuments.mockReturnValue(createQueryChain(1));

    const result = await service.findByFilter({
      apiMethod: "GET",
      cursor,
      size: "1",
      page: "4",
    } as never);

    expect(result.nextCursor).toMatch(/^\d+_[0-9a-f]{24}$/);
    expect(apiLogModel.find.mock.calls[0][0].$or).toHaveLength(2);
  });

  // 验证满页但没有 createdAt 时不生成游标
  it("满页但缺少时间时不生成游标", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: new Types.ObjectId(),
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          queryParams: {},
          pathParams: {},
          requestBody: {},
          responseTime: 1,
          createdAt: null,
        },
      ]),
    );
    apiLogModel.estimatedDocumentCount.mockReturnValue(createQueryChain(1));

    const result = await service.findByFilter({ size: "1" });

    expect(result.nextCursor).toBeNull();
  });

  // 验证跳页且无过滤条件时使用覆盖索引并还原顺序
  it("跳页无过滤条件时走覆盖索引并还原顺序", async () => {
    const { service, apiLogModel } = createService();
    const id1 = new Types.ObjectId();
    const id2 = new Types.ObjectId();
    const doc1 = {
      _id: id1,
      userId: 1,
      username: "alice",
      apiDescription: "查询",
      apiPath: "/users",
      apiMethod: "GET",
      queryParams: {},
      pathParams: {},
      requestBody: {},
      responseTime: 1,
    };
    const doc2 = { ...doc1, _id: id2 };
    const idChain = createQueryChain([{ _id: id1 }, { _id: id2 }]);
    const backChain = createQueryChain([doc2, doc1]);
    apiLogModel.find
      .mockReturnValueOnce(idChain)
      .mockReturnValueOnce(backChain);
    apiLogModel.estimatedDocumentCount.mockReturnValue(createQueryChain(2));

    const result = await service.findByFilter({ page: "2", size: "2" });

    expect(idChain.hint).toHaveBeenCalledWith("createdAt_-1__id_-1");
    expect(apiLogModel.find.mock.calls[0][1]).toEqual({ _id: 1 });
    expect(result.list.map((item) => item._id)).toEqual([id1, id2]);
  });

  // 验证跳页第一阶段为空时直接返回空列表
  it("跳页第一阶段为空时返回空列表", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValueOnce(createQueryChain([]));
    apiLogModel.countDocuments.mockReturnValue(createQueryChain(0));

    const result = await service.findByFilter({
      apiMethod: "GET",
      page: "3",
      size: "5",
    } as never);

    expect(result).toEqual({ total: 0, list: [], nextCursor: null });
    expect(apiLogModel.find).toHaveBeenCalledTimes(1);
  });

  // 验证跳页回表缺失文档被过滤
  it("跳页回表缺失文档被过滤", async () => {
    const { service, apiLogModel } = createService();
    const id1 = new Types.ObjectId();
    const id2 = new Types.ObjectId();
    apiLogModel.find
      .mockReturnValueOnce(createQueryChain([{ _id: id1 }, { _id: id2 }]))
      .mockReturnValueOnce(
        createQueryChain([
          {
            _id: id1,
            userId: 1,
            username: "alice",
            apiDescription: "查询",
            apiPath: "/users",
            apiMethod: "GET",
            queryParams: {},
            pathParams: {},
            requestBody: {},
            responseTime: 1,
          },
        ]),
      );
    apiLogModel.estimatedDocumentCount.mockReturnValue(createQueryChain(0));

    const result = await service.findByFilter({ page: "2", size: "1" });

    expect(result.list).toHaveLength(1);
  });
});

describe("ApiLogService.cleanupOldLogs", () => {
  // 验证首批为空时直接返回 0
  it("首批为空时返回 0", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValue(createQueryChain([]));

    await expect(
      service.cleanupOldLogs(new Date("2026-01-01T00:00:00.000Z")),
    ).resolves.toBe(0);
    expect(apiLogModel.deleteMany).not.toHaveBeenCalled();
  });

  // 验证批次不足上限时删除后退出并记录墓碑
  it("批次不足上限时删除后退出", async () => {
    const { service, apiLogModel, logDeletion } = createService();
    const id = new Types.ObjectId();
    const createdAt = new Date("2025-01-01T00:00:00.000Z");
    apiLogModel.find.mockReturnValue(
      createQueryChain([{ _id: id, createdAt }]),
    );
    apiLogModel.deleteMany.mockReturnValue(
      createQueryChain({ deletedCount: 1 }),
    );

    await expect(
      service.cleanupOldLogs(new Date("2026-01-01T00:00:00.000Z")),
    ).resolves.toBe(1);
    expect(logDeletion.recordDeletions).toHaveBeenCalledWith("api", [
      { id: String(id), createdAt },
    ]);
  });

  // 验证删除数为 0 时退出防止死循环
  it("删除数为 0 时退出", async () => {
    const { service, apiLogModel } = createService();
    apiLogModel.find.mockReturnValue(
      createQueryChain([{ _id: new Types.ObjectId(), createdAt: new Date() }]),
    );
    apiLogModel.deleteMany.mockReturnValue(
      createQueryChain({ deletedCount: 0 }),
    );

    await expect(
      service.cleanupOldLogs(new Date("2026-01-01T00:00:00.000Z")),
    ).resolves.toBe(0);
  });

  // 验证满批后继续下一批直到空批退出
  it("满批后继续下一批直到空批", async () => {
    const { service, apiLogModel } = createService();
    const batch = Array.from(
      { length: Defaults.LOG_CLEANUP_BATCH_SIZE },
      () => ({
        _id: new Types.ObjectId(),
        createdAt: new Date("2025-01-01T00:00:00.000Z"),
      }),
    );
    apiLogModel.find
      .mockReturnValueOnce(createQueryChain(batch))
      .mockReturnValueOnce(createQueryChain([]));
    apiLogModel.deleteMany.mockReturnValue(
      createQueryChain({ deletedCount: batch.length }),
    );

    await expect(
      service.cleanupOldLogs(new Date("2026-01-01T00:00:00.000Z")),
    ).resolves.toBe(Defaults.LOG_CLEANUP_BATCH_SIZE);
    expect(apiLogModel.find).toHaveBeenCalledTimes(2);
  });
});

describe("ApiLogService.findByCursor", () => {
  // 验证有效游标按 _id 过滤并格式化时间
  it("有效游标按 _id 过滤并格式化时间", async () => {
    const { service, apiLogModel } = createService();
    const cursor = new Types.ObjectId().toHexString();
    apiLogModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: new Types.ObjectId(),
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          responseTime: 5,
          createdAt: new Date("2026-01-01T00:00:00.000Z"),
        },
      ]),
    );

    const result = await service.findByCursor(cursor, 10);

    expect(apiLogModel.find.mock.calls[0][0]).toHaveProperty("_id.$gt");
    expect(result.nextCursor).toBeNull();
    expect(result.list[0]!.createdAt).toBe("2026-01-01 08:00:00");
  });

  // 验证非法游标无过滤且超页截断输出游标
  it("非法游标无过滤且超页截断输出游标", async () => {
    const { service, apiLogModel } = createService();
    const id1 = new Types.ObjectId();
    const id2 = new Types.ObjectId();
    apiLogModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: id1,
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          responseTime: 5,
          createdAt: null,
        },
        {
          _id: id2,
          userId: 1,
          username: "alice",
          apiDescription: "查询",
          apiPath: "/users",
          apiMethod: "GET",
          responseTime: 5,
          createdAt: null,
        },
      ]),
    );

    const result = await service.findByCursor("bad-cursor", -5);

    expect(apiLogModel.find).toHaveBeenCalledWith({});
    expect(result.list).toHaveLength(1);
    expect(result.nextCursor).toBe(String(id1));
    expect(result.list[0]!.createdAt).toBeUndefined();
  });
});

describe("ApiLogService 统计聚合", () => {
  // 验证平均响应时间聚合透传结果
  it("getApiAverageResponseTime 返回聚合结果", async () => {
    const { service, apiLogModel } = createService();
    const stats = [
      {
        api_path: "/users",
        api_method: "GET",
        api_description: "查询",
        avg_response_time: 12,
        count: 3,
      },
    ];
    apiLogModel.aggregate.mockReturnValue(createQueryChain(stats));

    await expect(service.getApiAverageResponseTime()).resolves.toBe(stats);
    const pipeline = apiLogModel.aggregate.mock.calls[0][0];
    expect(pipeline).toContainEqual({ $sort: { avg_response_time: -1 } });
  });

  // 验证调用次数聚合透传结果
  it("getCalledCount 返回聚合结果", async () => {
    const { service, apiLogModel } = createService();
    const stats = [
      {
        api_path: "/users",
        api_method: "GET",
        api_description: "查询",
        call_count: 5,
        avg_response_time: 12,
      },
    ];
    apiLogModel.aggregate.mockReturnValue(createQueryChain(stats));

    await expect(service.getCalledCount()).resolves.toBe(stats);
    const pipeline = apiLogModel.aggregate.mock.calls[0][0];
    expect(pipeline).toContainEqual({ $sort: { call_count: -1 } });
  });
});
