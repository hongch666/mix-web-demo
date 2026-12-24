import { Types } from "mongoose";
import { encodeCreatedAtCursor } from "src/common/utils";
import { ArticleLogService } from "./articleLog.service";

/**
 * 构造浏览分布用例所需的服务实例，索引初始化与远程调用全部替换为替身
 * @param aggregated 聚合返回的浏览记录
 * @param articles Spring 批量查询返回的文章
 */
function createService(
  aggregated: Array<Record<string, unknown>>,
  articles: Array<{ id: number; title: string }>,
): { service: ArticleLogService; aggregate: jest.Mock } {
  const aggregate = jest.fn().mockReturnValue({
    exec: jest.fn().mockResolvedValue(aggregated),
  });
  const logModel = {
    aggregate,
  };
  const springClient = {
    getArticleByIds: jest.fn().mockResolvedValue({ data: articles }),
  };
  const logDeletion = {
    recordDeletions: jest.fn().mockResolvedValue(undefined),
  };
  const service = new ArticleLogService(
    logModel as never,
    springClient as never,
    logDeletion as never,
  );
  return { service, aggregate };
}

afterEach(() => {
  jest.restoreAllMocks();
});

describe("ArticleLogService.getViewDistribution", () => {
  // 验证文章已删除（查不到标题）的浏览记录被丢弃，总浏览量与列表口径一致
  it("验证未知文章的浏览记录被丢弃", async () => {
    const { service } = createService(
      [
        { _id: 115, views: 18 },
        { _id: 8947, views: 12 },
      ],
      [{ id: 8947, title: "编程入门" }],
    );

    const result = await service.getViewDistribution(1);

    expect(result).toEqual({
      total_views: 12,
      articles: [{ article_id: 8947, title: "编程入门", views: 12 }],
    });
  });

  // 验证全部文章都查不到时返回空分布，不再产生未知文章占位
  it("验证文章全部缺失时返回空分布", async () => {
    const { service } = createService([{ _id: 115, views: 18 }], []);

    const result = await service.getViewDistribution(1);

    expect(result).toEqual({ total_views: 0, articles: [] });
  });
});

describe("ArticleLogService.getSearchKeywords", () => {
  // 验证返回关键词及搜索次数，名次由次数决定而不是关键词字典序
  it("验证返回关键词及搜索次数", async () => {
    const { service } = createService(
      [
        { _id: "python", count: 9 },
        { _id: "1. Spring2. Gin3. NestJS4. FastAPI", count: 1 },
      ],
      [],
    );

    const result = await service.getSearchKeywords();

    expect(result).toEqual([
      { keyword: "python", count: 9 },
      { keyword: "1. Spring2. Gin3. NestJS4. FastAPI", count: 1 },
    ]);
  });

  // 验证聚合按关键词计数并按次数倒序，避免退化成字典序排名
  it("验证聚合按次数统计并倒序排序", async () => {
    const { service, aggregate } = createService([], []);

    await service.getSearchKeywords();

    const pipeline = aggregate.mock.calls[0][0] as Array<
      Record<string, unknown>
    >;
    expect(pipeline).toContainEqual({
      $group: { _id: "$keyword", count: { $sum: 1 } },
    });
    expect(pipeline).toContainEqual({ $sort: { count: -1, _id: 1 } });
  });
});

/**
 * 构造带链式查询方法的模型替身
 * @param result exec 返回的结果
 */
function createQueryChain(result: unknown): Record<string, unknown> {
  const chain: Record<string, unknown> = {};
  for (const method of ["sort", "limit", "lean", "skip", "hint"]) {
    chain[method] = jest.fn(() => chain);
  }
  chain.exec = jest.fn().mockResolvedValue(result);
  return chain;
}

/**
 * 构造文章日志模型与远程客户端替身
 */
function createFullService(): {
  service: ArticleLogService;
  logModel: {
    insertMany: jest.Mock;
    findById: jest.Mock;
    findByIdAndDelete: jest.Mock;
    find: jest.Mock;
    deleteMany: jest.Mock;
    countDocuments: jest.Mock;
    estimatedDocumentCount: jest.Mock;
    aggregate: jest.Mock;
  };
  springClient: {
    getUsersByName: jest.Mock;
    getArticlesByTitle: jest.Mock;
    getUserByIds: jest.Mock;
    getArticleByIds: jest.Mock;
  };
  logDeletion: { recordDeletions: jest.Mock };
} {
  const logModel = {
    insertMany: jest.fn().mockResolvedValue(undefined),
    findById: jest.fn(),
    findByIdAndDelete: jest.fn(),
    find: jest.fn(),
    deleteMany: jest.fn(),
    countDocuments: jest.fn(),
    estimatedDocumentCount: jest.fn(),
    aggregate: jest.fn(),
  };
  const springClient = {
    getUsersByName: jest.fn(),
    getArticlesByTitle: jest.fn(),
    getUserByIds: jest.fn(),
    getArticleByIds: jest.fn(),
  };
  const logDeletion = {
    recordDeletions: jest.fn().mockResolvedValue(undefined),
  };
  const service = new ArticleLogService(
    logModel as never,
    springClient as never,
    logDeletion as never,
  );
  return { service, logModel, springClient, logDeletion };
}

describe("ArticleLogService.insertMany", () => {
  // 验证空数组直接返回不写库
  it("空数组不调用 insertMany", async () => {
    const { service, logModel } = createFullService();

    await service.insertMany([]);

    expect(logModel.insertMany).not.toHaveBeenCalled();
  });

  // 验证非空数组以 ordered:false 写入
  it("非空数组以 ordered:false 批量写入", async () => {
    const { service, logModel } = createFullService();
    const dtos = [{ userId: 1, articleId: 2 }] as never;

    await service.insertMany(dtos);

    expect(logModel.insertMany).toHaveBeenCalledWith(dtos, { ordered: false });
  });
});

describe("ArticleLogService.removeById", () => {
  // 验证记录不存在时抛出 404 业务异常
  it("记录不存在时抛出 404 且不写墓碑", async () => {
    const { service, logModel, logDeletion } = createFullService();
    logModel.findById.mockReturnValue(createQueryChain(null));

    await expect(service.removeById("missing")).rejects.toMatchObject({
      status: 404,
    });
    expect(logDeletion.recordDeletions).not.toHaveBeenCalled();
    expect(logModel.findByIdAndDelete).not.toHaveBeenCalled();
  });

  // 验证存在时先记录墓碑再删除并返回被删文档
  it("存在时先记录墓碑再删除", async () => {
    const { service, logModel, logDeletion } = createFullService();
    const createdAt = new Date("2026-01-01T00:00:00.000Z");
    const existing = { id: "log-1", createdAt };
    const deleted = { id: "log-1" };
    logModel.findById.mockReturnValue(createQueryChain(existing));
    logModel.findByIdAndDelete.mockReturnValue(createQueryChain(deleted));

    await expect(service.removeById("log-1")).resolves.toBe(deleted);
    expect(logDeletion.recordDeletions).toHaveBeenCalledWith("article", [
      { id: "log-1", createdAt },
    ]);
    expect(logModel.findByIdAndDelete).toHaveBeenCalledWith("log-1");
  });
});

describe("ArticleLogService.removeByIds", () => {
  // 验证存在缺失 ID 时抛出 404 且不删除
  it("存在缺失 ID 时抛出 404", async () => {
    const { service, logModel, logDeletion } = createFullService();
    logModel.find.mockReturnValue(
      createQueryChain([{ id: "log-1", createdAt: new Date() }]),
    );

    await expect(service.removeByIds(["log-1", "log-2"])).rejects.toMatchObject(
      {
        status: 404,
      },
    );
    expect(logDeletion.recordDeletions).not.toHaveBeenCalled();
    expect(logModel.deleteMany).not.toHaveBeenCalled();
  });

  // 验证全部存在时记录墓碑并批量删除
  it("全部存在时记录墓碑并批量删除", async () => {
    const { service, logModel, logDeletion } = createFullService();
    const createdAt = new Date("2026-01-01T00:00:00.000Z");
    logModel.find.mockReturnValue(
      createQueryChain([{ id: "log-1", createdAt }]),
    );
    logModel.deleteMany.mockReturnValue(createQueryChain({ deletedCount: 1 }));

    await expect(service.removeByIds(["log-1"])).resolves.toEqual({
      deletedCount: 1,
    });
    expect(logDeletion.recordDeletions).toHaveBeenCalledWith("article", [
      { id: "log-1", createdAt },
    ]);
    expect(logModel.find).toHaveBeenCalledWith({ _id: { $in: ["log-1"] } });
    expect(logModel.deleteMany).toHaveBeenCalledWith({
      _id: { $in: ["log-1"] },
    });
  });
});

describe("ArticleLogService.findByFilter", () => {
  // 验证无过滤条件时走单阶段查询、estimatedDocumentCount 并映射用户名标题与时间
  it("无过滤条件时映射列表字段与缺省值", async () => {
    const { service, logModel } = createFullService();
    const createdAt = new Date("2026-01-01T00:00:00.000Z");
    const updatedAt = new Date("2026-01-02T00:00:00.000Z");
    logModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: "a",
          userId: 7,
          articleId: 3,
          action: "view",
          content: {},
          msg: "ok",
          createdAt,
          updatedAt,
        },
        {
          _id: "b",
          userId: 8,
          articleId: 4,
          action: "view",
          content: null,
          msg: null,
          createdAt: null,
          updatedAt: null,
        },
      ]),
    );
    logModel.estimatedDocumentCount.mockReturnValue(createQueryChain(2));
    const loadUserNameMap = jest
      .spyOn(service, "loadUserNameMap")
      .mockResolvedValue({ 7: "alice" });
    const loadArticleTitleMap = jest
      .spyOn(service, "loadArticleTitleMap")
      .mockResolvedValue({ 3: "标题" });

    const result = await service.findByFilter({} as never);

    expect(logModel.find).toHaveBeenCalledWith({});
    expect(logModel.countDocuments).not.toHaveBeenCalled();
    expect(logModel.estimatedDocumentCount).toHaveBeenCalled();
    expect(loadUserNameMap).toHaveBeenCalledWith([7, 8]);
    expect(loadArticleTitleMap).toHaveBeenCalledWith([3, 4]);
    expect(result.total).toBe(2);
    expect(result.nextCursor).toBeNull();
    expect(result.list[0]).toEqual({
      _id: "a",
      userId: 7,
      username: "alice",
      articleId: 3,
      articleTitle: "标题",
      action: "view",
      content: {},
      msg: "ok",
      createdAt: "2026-01-01 08:00:00",
      updatedAt: "2026-01-02 08:00:00",
    });
    expect(result.list[1]).toMatchObject({
      username: "",
      articleTitle: "",
      createdAt: undefined,
      updatedAt: undefined,
    });
  });

  // 验证用户名与文章标题并行解析并作为 $in 过滤条件
  it("用户名与标题解析为 ID 列表过滤", async () => {
    const { service, logModel, springClient } = createFullService();
    logModel.find.mockReturnValue(createQueryChain([]));
    logModel.countDocuments.mockReturnValue(createQueryChain(0));
    springClient.getUsersByName.mockResolvedValue({ data: [{ id: 1 }] });
    springClient.getArticlesByTitle.mockResolvedValue({ data: [{ id: 2 }] });

    const result = await service.findByFilter({
      username: "alice",
      articleTitle: "标题",
      userId: "9",
      articleId: "8",
      action: "search",
      startTime: "2026-01-01 00:00:00",
      endTime: "2026-01-02 00:00:00",
      page: "2",
      size: "2",
    } as never);

    expect(springClient.getUsersByName).toHaveBeenCalledWith("alice");
    expect(springClient.getArticlesByTitle).toHaveBeenCalledWith("标题");
    expect(result).toEqual({ total: 0, list: [], nextCursor: null });
    const filters = logModel.countDocuments.mock.calls[0][0];
    expect(filters).toMatchObject({
      userId: { $in: [1] },
      articleId: { $in: [2] },
      action: "search",
    });
    expect(filters.createdAt.$gte).toBeInstanceOf(Date);
    expect(filters.createdAt.$lte).toBeInstanceOf(Date);
  });

  // 验证用户名查不到时直接返回空页且不查询文章
  it("用户名查不到时直接返回空页", async () => {
    const { service, logModel, springClient } = createFullService();
    springClient.getUsersByName.mockResolvedValue({});

    const result = await service.findByFilter({
      username: "nobody",
    } as never);

    expect(result).toEqual({ total: 0, list: [], nextCursor: null });
    expect(springClient.getArticlesByTitle).not.toHaveBeenCalled();
    expect(logModel.find).not.toHaveBeenCalled();
  });

  // 验证文章标题查不到时直接返回空页且不查询用户
  it("标题查不到时直接返回空页", async () => {
    const { service, springClient } = createFullService();
    springClient.getArticlesByTitle.mockResolvedValue({});

    const result = await service.findByFilter({
      articleTitle: "missing",
    } as never);

    expect(result).toEqual({ total: 0, list: [], nextCursor: null });
    expect(springClient.getUsersByName).not.toHaveBeenCalled();
  });

  // 验证带游标时走 seek 查询且在满页时生成下一页游标
  it("带游标查询时返回下一页游标", async () => {
    const { service, logModel } = createFullService();
    const cursorId = new Types.ObjectId();
    const cursorDate = new Date("2026-01-01T00:00:00.000Z");
    const cursor = encodeCreatedAtCursor(cursorDate, cursorId);
    logModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: new Types.ObjectId(),
          userId: 1,
          articleId: 2,
          action: "view",
          content: {},
          msg: "",
          createdAt: new Date("2026-01-01T00:00:00.000Z"),
        },
      ]),
    );
    logModel.countDocuments.mockReturnValue(createQueryChain(1));
    jest.spyOn(service, "loadUserNameMap").mockResolvedValue({});
    jest.spyOn(service, "loadArticleTitleMap").mockResolvedValue({});

    const result = await service.findByFilter({
      userId: "1",
      cursor,
      size: "1",
      page: "5",
    } as never);

    expect(result.nextCursor).toMatch(/^\d+_[0-9a-f]{24}$/);
    const filter = logModel.find.mock.calls[0][0];
    expect(filter.$or).toHaveLength(2);
    expect(logModel.countDocuments).toHaveBeenCalledWith({ userId: 1 });
  });

  // 验证跳页且无过滤条件时走覆盖索引提示与两阶段查询
  it("跳页无过滤条件时走覆盖索引提示并还原顺序", async () => {
    const { service, logModel } = createFullService();
    const id1 = new Types.ObjectId();
    const id2 = new Types.ObjectId();
    const doc1 = {
      _id: id1,
      userId: 1,
      articleId: 2,
      action: "view",
      content: {},
      msg: "",
      createdAt: new Date("2026-01-01T00:00:00.000Z"),
    };
    const doc2 = {
      _id: id2,
      userId: 1,
      articleId: 2,
      action: "view",
      content: {},
      msg: "",
      createdAt: new Date("2026-01-02T00:00:00.000Z"),
    };
    const idChain = createQueryChain([{ _id: id1 }, { _id: id2 }]);
    const backChain = createQueryChain([doc2, doc1]);
    logModel.find.mockReturnValueOnce(idChain).mockReturnValueOnce(backChain);
    logModel.estimatedDocumentCount.mockReturnValue(createQueryChain(2));
    jest.spyOn(service, "loadUserNameMap").mockResolvedValue({});
    jest.spyOn(service, "loadArticleTitleMap").mockResolvedValue({});

    const result = await service.findByFilter({ page: "2", size: "2" });

    expect(idChain.hint).toHaveBeenCalledWith("createdAt_-1__id_-1");
    expect(logModel.find.mock.calls[0][1]).toEqual({ _id: 1 });
    expect(result.list.map((item) => item._id)).toEqual([id1, id2]);
  });

  // 验证跳页第一阶段无结果时直接返回空页
  it("跳页第一阶段无结果时返回空列表", async () => {
    const { service, logModel } = createFullService();
    logModel.find.mockReturnValueOnce(createQueryChain([]));
    logModel.countDocuments.mockReturnValue(createQueryChain(0));

    const result = await service.findByFilter({
      action: "view",
      page: "3",
      size: "5",
    } as never);

    expect(result).toEqual({ total: 0, list: [], nextCursor: null });
    expect(logModel.find).toHaveBeenCalledTimes(1);
  });

  // 验证跳页回表丢失的文档被过滤掉
  it("跳页回表缺失文档时过滤", async () => {
    const { service, logModel } = createFullService();
    const id1 = new Types.ObjectId();
    const id2 = new Types.ObjectId();
    logModel.find
      .mockReturnValueOnce(createQueryChain([{ _id: id1 }, { _id: id2 }]))
      .mockReturnValueOnce(
        createQueryChain([
          {
            _id: id1,
            userId: 1,
            articleId: 2,
            action: "view",
            content: {},
            msg: "",
            createdAt: new Date("2026-01-01T00:00:00.000Z"),
          },
        ]),
      );
    logModel.estimatedDocumentCount.mockReturnValue(createQueryChain(0));
    jest.spyOn(service, "loadUserNameMap").mockResolvedValue({});
    jest.spyOn(service, "loadArticleTitleMap").mockResolvedValue({});

    const result = await service.findByFilter({ page: "2", size: "2" });

    expect(result.list).toHaveLength(1);
  });
});

describe("ArticleLogService 用户名与标题映射", () => {
  // 验证用户 ID 批量解析为用户名映射
  it("loadUserNameMap 返回 ID 到用户名的映射", async () => {
    const { service, springClient } = createFullService();
    springClient.getUserByIds.mockResolvedValue({
      data: [
        { id: 1, name: "alice" },
        { id: 2, name: "bob" },
      ],
    });

    await expect(service.loadUserNameMap([1, 2])).resolves.toEqual({
      1: "alice",
      2: "bob",
    });
  });

  // 验证用户响应缺失 data 时返回空映射
  it("loadUserNameMap 缺失 data 时返回空映射", async () => {
    const { service, springClient } = createFullService();
    springClient.getUserByIds.mockResolvedValue({});

    await expect(service.loadUserNameMap([1])).resolves.toEqual({});
  });

  // 验证文章 ID 批量解析为标题映射
  it("loadArticleTitleMap 返回 ID 到标题的映射", async () => {
    const { service, springClient } = createFullService();
    springClient.getArticleByIds.mockResolvedValue({
      data: [{ id: 3, title: "标题" }],
    });

    await expect(service.loadArticleTitleMap([3])).resolves.toEqual({
      3: "标题",
    });
  });

  // 验证文章响应缺失 data 时返回空映射
  it("loadArticleTitleMap 缺失 data 时返回空映射", async () => {
    const { service, springClient } = createFullService();
    springClient.getArticleByIds.mockResolvedValue({ data: null });

    await expect(service.loadArticleTitleMap([3])).resolves.toEqual({});
  });
});

describe("ArticleLogService.findByCursor", () => {
  // 验证有效游标按 _id 增量过滤并映射同步字段
  it("有效游标按 _id 过滤并返回空 nextCursor", async () => {
    const { service, logModel } = createFullService();
    const cursor = new Types.ObjectId().toHexString();
    const createdAt = new Date("2026-01-01T00:00:00.000Z");
    logModel.find.mockReturnValue(
      createQueryChain([
        {
          _id: new Types.ObjectId(),
          userId: 1,
          articleId: 2,
          action: "view",
          content: {},
          createdAt,
        },
      ]),
    );

    const result = await service.findByCursor(cursor, 0);

    expect(logModel.find.mock.calls[0][0]).toHaveProperty("_id.$gt");
    expect(result.list).toHaveLength(1);
    expect(result.nextCursor).toBeNull();
    expect(result.list[0]!.createdAt).toBe(createdAt);
  });

  // 验证非法游标退化为无过滤且超页时截断并输出 nextCursor
  it("非法游标无过滤且超页时截断", async () => {
    const { service, logModel } = createFullService();
    const id1 = new Types.ObjectId();
    const id2 = new Types.ObjectId();
    logModel.find.mockReturnValue(
      createQueryChain([
        { _id: id1, userId: 1, articleId: 2, action: "view", content: {} },
        { _id: id2, userId: 1, articleId: 2, action: "view", content: {} },
      ]),
    );

    const result = await service.findByCursor("invalid-cursor", -5);

    expect(logModel.find).toHaveBeenCalledWith({});
    expect(result.list).toHaveLength(1);
    expect(result.nextCursor).toBe(String(id1));
  });
});

describe("ArticleLogService.getSearchHistory", () => {
  // 验证聚合返回关键词列表且包含去重与限制阶段
  it("返回搜索关键词列表", async () => {
    const { service, logModel } = createFullService();
    logModel.aggregate.mockReturnValue(
      createQueryChain([{ keyword: "python" }, { keyword: "nestjs" }]),
    );

    const result = await service.getSearchHistory(7);

    expect(result).toEqual(["python", "nestjs"]);
    const pipeline = logModel.aggregate.mock.calls[0][0];
    expect(pipeline).toContainEqual({ $limit: 10 });
    expect(pipeline[0]).toEqual({ $match: { userId: 7, action: "search" } });
  });
});

describe("ArticleLogService.getViewDistribution 补充", () => {
  // 验证聚合无结果时返回空分布且不调用 Spring
  it("聚合无结果时返回空分布", async () => {
    const { service, springClient, logModel } = createFullService();
    logModel.aggregate.mockReturnValue(createQueryChain([]));

    await expect(service.getViewDistribution(1)).resolves.toEqual({
      total_views: 0,
      articles: [],
    });
    expect(springClient.getArticleByIds).not.toHaveBeenCalled();
  });

  // 验证 Spring 响应缺失 data 时文章列表为空且总浏览量为 0
  it("Spring 缺失 data 时丢弃全部浏览记录", async () => {
    const { service, springClient, logModel } = createFullService();
    logModel.aggregate.mockReturnValue(
      createQueryChain([{ _id: 1, views: 3 }]),
    );
    springClient.getArticleByIds.mockResolvedValue({ data: null });

    await expect(service.getViewDistribution(1)).resolves.toEqual({
      total_views: 0,
      articles: [],
    });
  });
});
