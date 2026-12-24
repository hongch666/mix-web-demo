import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { ConfigService } from "@nestjs/config";
import { BusinessException } from "src/common/exceptions";
import { LoggerService } from "src/module/common/logger";
import { detectOssRuntime, OssService } from "./oss.service";
import type { OssRuntime } from "./oss.tokens";

const OSS_CONFIG = {
  access_key_id: "unit-test-access-key",
  access_key_secret: "unit-test-access-secret",
  bucket_name: "unit-test-bucket",
  endpoint: "oss-cn-test.aliyuncs.com",
  put_timeout: "10",
};

describe("OssService", () => {
  const logger = {
    info: jest.fn(),
    error: jest.fn(),
    warning: jest.fn(),
    debug: jest.fn(),
  } as unknown as LoggerService;

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("getFileUrl 按 bucket 与 endpoint 拼接文件访问地址", async () => {
    const service = createConfiguredService();

    expect(service.getFileUrl("articles/test.docx")).toBe(
      "https://unit-test-bucket.oss-cn-test.aliyuncs.com/articles/test.docx",
    );
  });

  it("onModuleInit 缺少 OSS 配置时抛出 BusinessException", async () => {
    const service = createService({}, logger);

    await expect(service.onModuleInit()).rejects.toBeInstanceOf(
      BusinessException,
    );
  });

  it("uploadFile 默认按 ali-oss 策略上传并返回访问地址", async () => {
    const service = createConfiguredService();
    const uploadCalls: Array<[string, string]> = [];
    (
      service as unknown as {
        uploadFileWithAliOss: (
          localFile: string,
          ossFile: string,
        ) => Promise<unknown>;
        uploadFileWithBun: (
          localFile: string,
          ossFile: string,
        ) => Promise<unknown>;
      }
    ).uploadFileWithAliOss = async (localFile, ossFile) => {
      uploadCalls.push([localFile, ossFile]);
      return {};
    };
    (
      service as unknown as {
        uploadFileWithBun: (
          localFile: string,
          ossFile: string,
        ) => Promise<unknown>;
      }
    ).uploadFileWithBun = async (localFile, ossFile) => {
      uploadCalls.push([localFile, ossFile]);
      return {};
    };
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "oss-service-test-"));
    const localFile = path.join(tempDir, "upload.txt");
    fs.writeFileSync(localFile, "test file", "utf8");
    try {
      const url = await service.uploadFile(localFile, "test/upload.txt");
      expect(url).toBe(
        "https://unit-test-bucket.oss-cn-test.aliyuncs.com/test/upload.txt",
      );
      expect(uploadCalls).toEqual([[localFile, "test/upload.txt"]]);
    } finally {
      tCleanup(tempDir);
    }
  });

  it("ali-oss 上传完成后立即清理超时定时器", async () => {
    const service = createConfiguredService();
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn().mockResolvedValue({ url: "ok" }) },
    });
    const clearSpy = jest.spyOn(global, "clearTimeout");

    try {
      const upload = (
        service as unknown as {
          uploadFileWithAliOss: (
            localFile: string,
            ossFile: string,
          ) => Promise<unknown>;
        }
      ).uploadFileWithAliOss("local.txt", "key.txt");

      await expect(upload).resolves.toEqual({ url: "ok" });
      expect(clearSpy).toHaveBeenCalledTimes(1);
    } finally {
      clearSpy.mockRestore();
    }
  });

  // 验证批量删除调用 ali-oss 的 deleteMulti：6.x 已移除 del，旧实现会抛 TypeError
  it("验证批量删除调用 deleteMulti", async () => {
    const service = createConfiguredService();
    const deleteMulti = jest.fn().mockResolvedValue({ deleted: ["pic/a.png"] });
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn(), list: jest.fn(), deleteMulti },
    });

    await expect(service.deleteObjects(["pic/a.png"])).resolves.toBe(1);

    expect(deleteMulti).toHaveBeenCalledWith(["pic/a.png"], { quiet: true });
  });

  // 验证超过单次上限时按 1000 个分片调用，避免触发 OSS 批量删除限制
  it("验证批量删除按 1000 个分片调用", async () => {
    const service = createConfiguredService();
    const deleteMulti = jest.fn().mockResolvedValue({ deleted: [] });
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn(), list: jest.fn(), deleteMulti },
    });
    const keys: string[] = Array.from(
      { length: 1001 },
      (_, index) => `pic/${index}.png`,
    );

    await expect(service.deleteObjects(keys)).resolves.toBe(1001);

    expect(deleteMulti).toHaveBeenCalledTimes(2);
    expect(deleteMulti).toHaveBeenNthCalledWith(1, keys.slice(0, 1000), {
      quiet: true,
    });
    expect(deleteMulti).toHaveBeenNthCalledWith(2, keys.slice(1000), {
      quiet: true,
    });
  });

  // 验证 Bun 策略通过 fetch 删除对象，不调用 ali-oss 客户端
  it("验证 Bun 策略按 key 发起 DELETE 请求", async () => {
    const service = createConfiguredService("bun");
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn(), list: jest.fn(), deleteMulti: jest.fn() },
    });
    const deleteMulti = (
      service as unknown as { client: { deleteMulti: jest.Mock } }
    ).client.deleteMulti;
    const originalFetch: typeof fetch = globalThis.fetch;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      status: 200,
      statusText: "OK",
    } as Response);
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    try {
      await expect(service.deleteObjects(["pic/a.png"])).resolves.toBe(1);

      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(fetchMock).toHaveBeenCalledWith(
        "https://unit-test-bucket.oss-cn-test.aliyuncs.com/pic/a.png",
        expect.objectContaining({ method: "DELETE" }),
      );
      expect(deleteMulti).not.toHaveBeenCalled();
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});

function createService(
  ossConfig: Record<string, unknown>,
  logger: LoggerService,
  runtime: OssRuntime = "ali-oss",
): OssService {
  const configService = {
    get: jest.fn((key: string) => (key === "oss" ? ossConfig : undefined)),
  } as unknown as ConfigService;
  return new OssService(configService, logger, null, runtime);
}

function tCleanup(tempDir: string): void {
  try {
    fs.rmSync(tempDir, { recursive: true, force: true });
  } catch {
    // 测试进程会在退出时回收临时目录
  }
}

function createConfiguredService(runtime: OssRuntime = "ali-oss"): OssService {
  const service = createService(
    OSS_CONFIG,
    {
      info: jest.fn(),
      error: jest.fn(),
      warning: jest.fn(),
      debug: jest.fn(),
    } as unknown as LoggerService,
    runtime,
  );
  Object.assign(service as unknown as Record<string, unknown>, {
    bucketName: OSS_CONFIG.bucket_name,
    endpoint: OSS_CONFIG.endpoint,
    accessKeyId: OSS_CONFIG.access_key_id,
    accessKeySecret: OSS_CONFIG.access_key_secret,
    putTimeout: 10_000,
  });
  return service;
}

/**
 * 构造带可注入 OSS 客户端的服务实例
 * @param client OSS 客户端替身
 * @param runtime 运行时策略
 * @param config OSS 配置
 */
function createWithClient(
  client: Record<string, unknown> | null,
  runtime: OssRuntime = "ali-oss",
  config: Record<string, unknown> = OSS_CONFIG,
): OssService {
  const configService = {
    get: jest.fn((key: string) => (key === "oss" ? config : undefined)),
  } as unknown as ConfigService;
  return new OssService(
    configService,
    {
      info: jest.fn(),
      error: jest.fn(),
      warning: jest.fn(),
      debug: jest.fn(),
    } as unknown as LoggerService,
    client as never,
    runtime,
  );
}

/**
 * 创建临时文件供上传用例使用
 */
function createTempFile(content = "test file"): {
  localFile: string;
  cleanup: () => void;
} {
  const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "oss-service-test-"));
  const localFile = path.join(tempDir, "upload.txt");
  fs.writeFileSync(localFile, content, "utf8");
  return { localFile, cleanup: () => tCleanup(tempDir) };
}

describe("OssService 初始化与配置", () => {
  // 验证 camelCase 配置键同样可用并计算超时下限
  it("支持 camelCase 配置键并读取超时配置", async () => {
    const service = createWithClient({ put: jest.fn() }, "ali-oss", {
      accessKeyId: "camel-key",
      accessKeySecret: "camel-secret",
      bucketName: "camel-bucket",
      endpoint: "oss-camel.example.com",
      putTimeout: "5",
    });

    await service.onModuleInit();

    expect(service.getFileUrl("a/b.txt")).toBe(
      "https://camel-bucket.oss-camel.example.com/a/b.txt",
    );
    expect(service.getUrlPrefix()).toBe(
      "https://camel-bucket.oss-camel.example.com/",
    );
    expect((service as unknown as { putTimeout: number }).putTimeout).toBe(
      10_000,
    );
    expect((service as unknown as { client: unknown }).client).toEqual({
      put: expect.any(Function),
    });
  });

  // 验证较大的超时配置按秒转换为毫秒
  it("较大超时配置按秒转换为毫秒", async () => {
    const service = createWithClient({ put: jest.fn() }, "ali-oss", {
      ...OSS_CONFIG,
      put_timeout: "30",
    });

    await service.onModuleInit();

    expect((service as unknown as { putTimeout: number }).putTimeout).toBe(
      30_000,
    );
  });

  // 验证 Bun 运行时初始化时记录兼容提示
  it("Bun 运行时记录兼容提示", async () => {
    const logger = {
      info: jest.fn(),
      error: jest.fn(),
    };
    const configService = {
      get: jest.fn(() => OSS_CONFIG),
    } as unknown as ConfigService;
    const service = new OssService(
      configService,
      logger as unknown as LoggerService,
      null,
      "bun",
    );

    await service.onModuleInit();

    expect(logger.info).toHaveBeenCalledWith(expect.stringContaining("Bun"));
  });

  // 验证未显式传入运行时按进程版本自动探测
  it("未传运行时按进程版本探测", () => {
    const configService = {
      get: jest.fn(() => OSS_CONFIG),
    } as unknown as ConfigService;
    const logger = { info: jest.fn(), error: jest.fn() };
    const service = new OssService(configService, logger as never);
    const versions = process.versions as { bun?: string };
    const original = versions.bun;
    try {
      if (original === undefined) {
        versions.bun = "1.2.0";
        expect(detectOssRuntime()).toBe("bun");
        delete versions.bun;
        expect(detectOssRuntime()).toBe("ali-oss");
        expect((service as unknown as { runtime: string }).runtime).toBe(
          "ali-oss",
        );
      } else {
        expect(detectOssRuntime()).toBe("bun");
        expect((service as unknown as { runtime: string }).runtime).toBe("bun");
      }
      expect(service).toBeInstanceOf(OssService);
    } finally {
      if (original === undefined) {
        delete versions.bun;
      } else {
        versions.bun = original;
      }
    }
  });
});

describe("OssService.uploadFile 实际路径", () => {
  // 验证本地文件不存在时转换为内部错误
  it("本地文件不存在时抛出内部错误", async () => {
    const service = createConfiguredService();
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn() },
    });

    await expect(
      service.uploadFile(
        path.join(os.tmpdir(), "not-exists-file-oss.txt"),
        "test/a.txt",
      ),
    ).rejects.toMatchObject({ status: 500 });
  });

  // 验证 ali-oss 上传成功并清理临时文件
  it("ali-oss 上传成功返回访问地址", async () => {
    const { localFile, cleanup } = createTempFile();
    const put = jest.fn().mockResolvedValue({ name: "test/a.txt" });
    const service = createWithClient({ put });
    await service.onModuleInit();
    try {
      await expect(service.uploadFile(localFile, "test/a.txt")).resolves.toBe(
        "https://unit-test-bucket.oss-cn-test.aliyuncs.com/test/a.txt",
      );
      expect(put).toHaveBeenCalledWith("test/a.txt", localFile);
    } finally {
      cleanup();
    }
  });

  // 验证 ali-oss 客户端未初始化时上传失败
  it("客户端未初始化时超时路径抛出 503", async () => {
    const service = createConfiguredService();
    (service as unknown as { putTimeout: number }).putTimeout = 5;

    await expect(
      (
        service as unknown as {
          uploadFileWithAliOss: (
            localFile: string,
            ossFile: string,
          ) => Promise<unknown>;
        }
      ).uploadFileWithAliOss("a.txt", "a.txt"),
    ).rejects.toMatchObject({ status: 503 });
  });

  // 验证 ali-oss 上传超时后抛出超时错误
  it("ali-oss 上传超时抛出错误", async () => {
    const service = createConfiguredService();
    (service as unknown as { putTimeout: number }).putTimeout = 5;
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn(() => new Promise(() => undefined)) },
    });

    await expect(
      (
        service as unknown as {
          uploadFileWithAliOss: (
            localFile: string,
            ossFile: string,
          ) => Promise<unknown>;
        }
      ).uploadFileWithAliOss("a.txt", "a.txt"),
    ).rejects.toThrow(/超时/);
  });

  // 验证 Bun 上传成功且 URL 路径分段编码
  it("Bun 上传成功返回结果", async () => {
    const { localFile, cleanup } = createTempFile();
    const service = createWithClient(null, "bun");
    await service.onModuleInit();
    const originalFetch = globalThis.fetch;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      status: 200,
      statusText: "OK",
    } as Response);
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    try {
      const result = (await (
        service as unknown as {
          uploadFileWithBun: (
            localFile: string,
            ossFile: string,
          ) => Promise<Record<string, unknown>>;
        }
      ).uploadFileWithBun(localFile, "/dir/中文 文件.txt")) as {
        name: string;
        url: string;
        res: Record<string, unknown>;
      };

      expect(result.name).toBe("dir/中文 文件.txt");
      expect(result.url).toBe(
        "https://unit-test-bucket.oss-cn-test.aliyuncs.com/dir/中文 文件.txt",
      );
      expect(result.res).toEqual({ status: 200, statusText: "OK" });
      expect(fetchMock.mock.calls[0][0]).toContain(
        encodeURIComponent("中文 文件.txt"),
      );
      expect((fetchMock.mock.calls[0][1] as RequestInit).headers).toMatchObject(
        { "Content-Type": "application/octet-stream" },
      );
    } finally {
      globalThis.fetch = originalFetch;
      cleanup();
    }
  });

  // 验证 Bun 上传响应非成功状态时抛出带状态码的错误
  it("Bun 上传响应非成功状态时抛出错误", async () => {
    const { localFile, cleanup } = createTempFile();
    const service = createWithClient(null, "bun");
    await service.onModuleInit();
    const originalFetch = globalThis.fetch;
    globalThis.fetch = jest.fn().mockResolvedValue({
      ok: false,
      status: 403,
      statusText: "Forbidden",
      text: jest.fn().mockResolvedValue("denied"),
    } as unknown as Response) as unknown as typeof fetch;
    try {
      await expect(
        (
          service as unknown as {
            uploadFileWithBun: (
              localFile: string,
              ossFile: string,
            ) => Promise<unknown>;
          }
        ).uploadFileWithBun(localFile, "dir/a.txt"),
      ).rejects.toThrow(/403/);
    } finally {
      globalThis.fetch = originalFetch;
      cleanup();
    }
  });

  // 验证 Bun 上传超时被中止时转换为 504
  it("Bun 上传超时转换为 504", async () => {
    const { localFile, cleanup } = createTempFile();
    const service = createWithClient(null, "bun");
    await service.onModuleInit();
    (service as unknown as { putTimeout: number }).putTimeout = 1;
    const originalFetch = globalThis.fetch;
    globalThis.fetch = jest.fn(
      (_url: unknown, init?: { signal?: AbortSignal }) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(new Error("aborted")),
          );
        }),
    ) as unknown as typeof fetch;
    try {
      await expect(
        (
          service as unknown as {
            uploadFileWithBun: (
              localFile: string,
              ossFile: string,
            ) => Promise<unknown>;
          }
        ).uploadFileWithBun(localFile, "dir/a.txt"),
      ).rejects.toMatchObject({ status: 504 });
    } finally {
      globalThis.fetch = originalFetch;
      cleanup();
    }
  });

  // 验证 Bun 上传网络异常且未超时时原样抛出
  it("Bun 上传网络异常原样抛出", async () => {
    const { localFile, cleanup } = createTempFile();
    const service = createWithClient(null, "bun");
    await service.onModuleInit();
    const originalFetch = globalThis.fetch;
    globalThis.fetch = jest
      .fn()
      .mockRejectedValue(new Error("network down")) as unknown as typeof fetch;
    try {
      await expect(
        (
          service as unknown as {
            uploadFileWithBun: (
              localFile: string,
              ossFile: string,
            ) => Promise<unknown>;
          }
        ).uploadFileWithBun(localFile, "dir/a.txt"),
      ).rejects.toThrow("network down");
    } finally {
      globalThis.fetch = originalFetch;
      cleanup();
    }
  });
});

describe("OssService.listObjects 与 deleteObjects", () => {
  // 验证客户端未初始化时列取对象抛出 503
  it("客户端未初始化时列取抛出 503", async () => {
    const service = createConfiguredService();

    await expect(service.listObjects("pic/")).rejects.toMatchObject({
      status: 503,
    });
  });

  // 验证 ali-oss 分页列取并映射对象信息
  it("ali-oss 分页列取对象并映射字段", async () => {
    const list = jest
      .fn()
      .mockResolvedValueOnce({
        objects: [
          {
            name: "pic/a.png",
            size: 10,
            lastModified: "2026-01-01T00:00:00.000Z",
          },
          { name: "", size: 1 },
        ],
        isTruncated: true,
        nextMarker: "marker-2",
      })
      .mockResolvedValueOnce({
        objects: [{ name: "pic/b.png", size: 20 }],
        isTruncated: true,
        nextMarker: undefined,
      });
    const service = createWithClient({ list });
    await service.onModuleInit();

    const result = await service.listObjects("pic/");

    expect(list).toHaveBeenCalledTimes(2);
    expect(list).toHaveBeenNthCalledWith(1, {
      prefix: "pic/",
      marker: "",
      "max-keys": 1000,
    });
    expect(list).toHaveBeenNthCalledWith(2, {
      prefix: "pic/",
      marker: "marker-2",
      "max-keys": 1000,
    });
    expect(result).toEqual([
      {
        name: "pic/a.png",
        size: 10,
        lastModified: Date.parse("2026-01-01T00:00:00.000Z"),
      },
      { name: "pic/b.png", size: 20, lastModified: undefined },
    ]);
  });

  // 验证 ali-oss 返回空对象列表时正常返回空数组
  it("ali-oss 列取空结果返回空数组", async () => {
    const list = jest.fn().mockResolvedValue({ objects: undefined });
    const service = createWithClient({ list });
    await service.onModuleInit();

    await expect(service.listObjects("pdf/")).resolves.toEqual([]);
  });

  // 验证 Bun 列取解析 XML 并处理续页游标
  it("Bun 列取解析 XML 与续页游标", async () => {
    const service = createWithClient({ list: jest.fn() }, "bun");
    await service.onModuleInit();
    const xml1 =
      "<Contents><Key>pic/a&lt;&gt;&quot;&apos;&amp;.png</Key><Size>12</Size><LastModified>2026-01-01T00:00:00.000Z</LastModified></Contents>" +
      "<Contents><Key>pic/no-size.txt</Key><LastModified>not-a-date</LastModified></Contents>" +
      "<Contents></Contents>" +
      "<NextContinuationToken>token-1</NextContinuationToken>";
    const xml2 = "<Contents><Key>pic/b.png</Key><Size>5</Size></Contents>";
    const originalFetch = globalThis.fetch;
    const fetchMock = jest
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        text: jest.fn().mockResolvedValue(xml1),
      } as unknown as Response)
      .mockResolvedValueOnce({
        ok: true,
        text: jest.fn().mockResolvedValue(xml2),
      } as unknown as Response);
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    try {
      const result = await service.listObjects("pic/");

      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(String(fetchMock.mock.calls[0][0])).toContain("list-type=2");
      expect(String(fetchMock.mock.calls[0][0])).toContain("prefix=pic%2F");
      expect(String(fetchMock.mock.calls[1][0])).toContain(
        "continuation-token=token-1",
      );
      expect(result).toEqual([
        {
          name: "pic/a<>\"'&.png",
          size: 12,
          lastModified: Date.parse("2026-01-01T00:00:00.000Z"),
        },
        {
          name: "pic/no-size.txt",
          size: undefined,
          lastModified: undefined,
        },
        {
          name: "pic/b.png",
          size: 5,
          lastModified: undefined,
        },
      ]);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // 验证 Bun 列取非成功状态时抛出错误
  it("Bun 列取响应非成功时抛出错误", async () => {
    const service = createWithClient({ list: jest.fn() }, "bun");
    await service.onModuleInit();
    const originalFetch = globalThis.fetch;
    globalThis.fetch = jest.fn().mockResolvedValue({
      ok: false,
      status: 500,
      statusText: "Internal Server Error",
    } as Response) as unknown as typeof fetch;
    try {
      await expect(service.listObjects("pic/")).rejects.toThrow(/500/);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  // 验证空 key 数组直接返回 0
  it("删除空数组直接返回 0", async () => {
    const service = createConfiguredService();

    await expect(service.deleteObjects([])).resolves.toBe(0);
  });

  // 验证客户端未初始化时删除抛出 503
  it("客户端未初始化时删除抛出 503", async () => {
    const service = createConfiguredService();

    await expect(service.deleteObjects(["pic/a.png"])).rejects.toMatchObject({
      status: 503,
    });
  });

  // 验证 Bun 删除时 404 视为成功且非 404 失败抛出异常
  it("Bun 删除 404 视为成功，其他非成功状态抛出异常", async () => {
    const service = createConfiguredService("bun");
    Object.assign(service as unknown as Record<string, unknown>, {
      client: { put: jest.fn(), list: jest.fn(), deleteMulti: jest.fn() },
    });
    const originalFetch = globalThis.fetch;
    const fetchMock = jest
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 404,
        statusText: "Not Found",
      } as Response)
      .mockResolvedValueOnce({ ok: true, status: 200 } as Response)
      .mockResolvedValueOnce({
        ok: false,
        status: 500,
        statusText: "Server Error",
      } as Response);
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    try {
      await expect(
        service.deleteObjects(["/pic/a.png", "pic/b.png"]),
      ).resolves.toBe(2);
      await expect(service.deleteObjects(["pic/c.png"])).rejects.toThrow(/500/);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});

describe("OssService URL 与清理前缀", () => {
  // 验证 extractKey 拒绝空值与异源地址，解析同源地址时去掉查询串并解码
  it("extractKey 按前缀校验并解码对象 key", () => {
    const service = createConfiguredService();

    expect(service.extractKey(null)).toBeNull();
    expect(service.extractKey(undefined)).toBeNull();
    expect(
      service.extractKey("https://other-bucket.example.com/pic/a.png"),
    ).toBeNull();
    expect(
      service.extractKey("https://unit-test-bucket.oss-cn-test.aliyuncs.com/"),
    ).toBeNull();
    expect(
      service.extractKey(
        "https://unit-test-bucket.oss-cn-test.aliyuncs.com/pic/a%20b.png?v=1#top",
      ),
    ).toBe("pic/a b.png");
  });

  // 验证清理前缀白名单判断
  it("isAllowedCleanupKey 判断前缀白名单", () => {
    const service = createConfiguredService();

    expect(service.isAllowedCleanupKey("pic/a.png")).toBe(true);
    expect(service.isAllowedCleanupKey("articles/a.docx")).toBe(true);
    expect(service.isAllowedCleanupKey("other/a.png")).toBe(false);
  });
});
