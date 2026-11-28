import { HttpCode } from "src/common/constants";
import { DownloadService } from "./download.service";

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
  const service = new DownloadService(
    springClient as never,
    {} as never,
    { uploadFile: jest.fn() } as never,
    {} as never,
    { error: jest.fn(), info: jest.fn() } as never,
    { get: jest.fn(() => userId) } as never,
  );
  return { service, springClient };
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
});
