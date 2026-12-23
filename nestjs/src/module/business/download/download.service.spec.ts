import { HttpCode } from "src/common/constants";
import { DownloadService } from "./download.service";

// puppeteer 依赖的 env-paths 在 Bun 安装布局下被提升为 ESM-only 版本，Jest 的 CJS require 无法加载，单测不执行真实浏览器，这里提供 launch 桩
jest.mock("puppeteer", () => ({ launch: jest.fn() }));

/**
 * 构造下载服务与远程客户端桩，文章作者、发布状态与当前用户可按用例指定
 * @param userId 当前登录用户 ID
 * @param articleUserId 文章作者 ID
 * @param options 管理员判定结果与文章状态
 */
function createService(
  userId: number | undefined,
  articleUserId: number,
  options: { isAdmin?: boolean; status?: number } = {},
): {
  service: DownloadService;
  springClient: {
    getArticleById: jest.Mock;
    getUserById: jest.Mock;
    isAdminUser: jest.Mock;
  };
  downloadRepository: { insert: jest.Mock };
} {
  const springClient = {
    getArticleById: jest.fn().mockResolvedValue({
      data: {
        id: 1,
        title: "标题",
        content: "内容",
        user_id: articleUserId,
        status: options.status ?? 1,
      },
    }),
    getUserById: jest
      .fn()
      .mockResolvedValue({ data: { id: articleUserId, name: "alice" } }),
    isAdminUser: jest
      .fn()
      .mockResolvedValue({ data: options.isAdmin ?? false }),
  };
  const downloadRepository = {
    insert: jest.fn().mockResolvedValue(undefined),
  };
  const service = new DownloadService(
    springClient as never,
    {} as never,
    { uploadFile: jest.fn() } as never,
    {} as never,
    { error: jest.fn(), info: jest.fn() } as never,
    { get: jest.fn(() => userId) } as never,
    downloadRepository as never,
  );
  return { service, springClient, downloadRepository };
}

/**
 * 替换 OSS 上传实现，避免下载用例访问真实存储
 * @param service 下载服务实例
 */
function stubUpload(service: DownloadService): void {
  (service as unknown as { uploadFileToOSS: jest.Mock }).uploadFileToOSS = jest
    .fn()
    .mockResolvedValue("https://oss/x.md");
}

describe("DownloadService", () => {
  // 验证 OSS 上传失败时转换为业务异常
  it("验证 OSS 上传失败转换为业务异常", async () => {
    const service = new DownloadService(
      {} as never,
      {} as never,
      { uploadFile: jest.fn().mockRejectedValue(new Error("failed")) } as never,
      {} as never,
      { error: jest.fn() } as never,
      { get: jest.fn() } as never,
      { insert: jest.fn() } as never,
    );
    await expect(service.uploadFileToOSS("a.txt", "a.txt")).rejects.toThrow();
  });

  // 验证已发布文章任何人可下载且不查询管理员身份
  it("验证已发布文章任何人可下载", async () => {
    const { service, springClient } = createService(7, 9, { status: 1 });
    stubUpload(service);

    await expect(service.exportMarkdownAndUpload(1)).resolves.toBe(
      "https://oss/x.md",
    );
    expect(springClient.isAdminUser).not.toHaveBeenCalled();
  });

  // 验证已发布文章未登录也可下载
  it("验证已发布文章未登录也可下载", async () => {
    const { service, springClient } = createService(undefined, 9, {
      status: 1,
    });
    stubUpload(service);

    await expect(service.exportMarkdownAndUpload(1)).resolves.toBe(
      "https://oss/x.md",
    );
    expect(springClient.isAdminUser).not.toHaveBeenCalled();
  });

  // 验证下载他人草稿且非管理员时拒绝
  it("验证下载他人草稿且非管理员时返回403", async () => {
    const { service, springClient } = createService(7, 9, { status: 0 });

    await expect(service.exportMarkdownAndUpload(1)).rejects.toMatchObject({
      status: HttpCode.FORBIDDEN,
    });
    expect(springClient.isAdminUser).toHaveBeenCalledWith(7);
  });

  // 验证草稿作者本人可下载且不查询管理员身份
  it("验证草稿作者本人可下载", async () => {
    const { service, springClient } = createService(7, 7, { status: 0 });
    stubUpload(service);

    await expect(service.exportMarkdownAndUpload(1)).resolves.toBe(
      "https://oss/x.md",
    );
    expect(springClient.isAdminUser).not.toHaveBeenCalled();
  });

  // 验证管理员可以下载他人草稿
  it("验证管理员可以下载他人草稿", async () => {
    const { service, springClient } = createService(7, 9, {
      status: 0,
      isAdmin: true,
    });
    stubUpload(service);

    await expect(service.exportMarkdownAndUpload(1)).resolves.toBe(
      "https://oss/x.md",
    );
    expect(springClient.isAdminUser).toHaveBeenCalledWith(7);
  });

  // 验证未登录下载他人草稿时返回未认证
  it("验证未登录下载草稿时返回401", async () => {
    const { service } = createService(undefined, 9, { status: 0 });

    await expect(service.exportMarkdownAndUpload(1)).rejects.toMatchObject({
      status: HttpCode.UNAUTHORIZED,
    });
  });

  // 验证下载成功后写入下载记录且记录中不包含任何链接字段
  it("下载成功后记录格式与用户且不包含链接", async () => {
    const { service, downloadRepository } = createService(7, 9, {
      status: 1,
    });
    stubUpload(service);

    await expect(service.exportMarkdownAndUpload(1)).resolves.toBe(
      "https://oss/x.md",
    );

    expect(downloadRepository.insert).toHaveBeenCalledTimes(1);
    const inserted: Record<string, unknown> = downloadRepository.insert.mock
      .calls[0][0] as Record<string, unknown>;
    expect(inserted).toEqual({
      article_id: "1",
      user_id: "7",
      format: "markdown",
      status: "success",
      error_message: null,
    });
    expect(inserted).not.toHaveProperty("oss_url");
    expect(inserted).not.toHaveProperty("oss_key");
  });

  // 验证公开文章匿名下载时记录的用户为空
  it("匿名下载公开文章时记录用户为空", async () => {
    const { service, downloadRepository } = createService(undefined, 9, {
      status: 1,
    });
    stubUpload(service);

    await service.exportMarkdownAndUpload(1);

    expect(downloadRepository.insert).toHaveBeenCalledWith(
      expect.objectContaining({
        article_id: "1",
        user_id: null,
        status: "success",
      }),
    );
  });

  // 验证下载失败时记录失败结果并保留原异常
  it("下载失败时记录失败状态并继续抛出异常", async () => {
    const { service, downloadRepository } = createService(7, 9, {
      status: 0,
    });

    await expect(service.exportMarkdownAndUpload(1)).rejects.toMatchObject({
      status: HttpCode.FORBIDDEN,
    });

    expect(downloadRepository.insert).toHaveBeenCalledWith(
      expect.objectContaining({
        article_id: "1",
        user_id: "7",
        format: "markdown",
        status: "failed",
      }),
    );
  });

  // 验证下载记录写入异常时不影响导出结果
  it("下载记录写入失败时仍返回下载链接", async () => {
    const { service, downloadRepository } = createService(7, 9, {
      status: 1,
    });
    downloadRepository.insert.mockRejectedValue(new Error("db down"));
    stubUpload(service);

    await expect(service.exportMarkdownAndUpload(1)).resolves.toBe(
      "https://oss/x.md",
    );
  });
});
