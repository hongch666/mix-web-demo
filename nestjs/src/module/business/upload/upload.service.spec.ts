import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { Readable } from "node:stream";
import { UploadService } from "./upload.service";

/**
 * 构造 UploadService 测试实例，OSS/账本/CLS 依赖全部用桩替换
 */
function buildService(
  overrides: {
    oss?: Record<string, unknown>;
    ledger?: Record<string, unknown>;
    cls?: Record<string, unknown>;
  } = {},
): UploadService {
  const oss = overrides.oss ?? { uploadFile: jest.fn() };
  const ledger = overrides.ledger ?? { register: jest.fn() };
  const cls = overrides.cls ?? { get: jest.fn() };
  const config = { get: jest.fn().mockReturnValue(os.tmpdir()) };
  return new UploadService(
    oss as never,
    config as never,
    { info: jest.fn(), error: jest.fn(), warning: jest.fn() } as never,
    ledger as never,
    cls as never,
  );
}

describe("UploadService", () => {
  // 验证本地文件上传委托给 OSS 并登记账本（内部来源）
  it("本地文件上传委托给 OSS 并登记 internal 来源", async () => {
    const uploadFile = jest.fn().mockResolvedValue("https://oss/file");
    const register = jest.fn().mockResolvedValue(true);
    const service = buildService({
      oss: { uploadFile },
      ledger: { register },
    });

    await expect(
      service.uploadFile("local.txt", "articles/remote.txt"),
    ).resolves.toBe("https://oss/file");
    expect(uploadFile).toHaveBeenCalledWith("local.txt", "articles/remote.txt");
    expect(register).toHaveBeenCalledWith(
      expect.objectContaining({
        ossKey: "articles/remote.txt",
        source: "internal",
        prefixType: "articles",
      }),
    );
  });

  // 验证上传非 PDF 文件时返回参数错误
  it("非 PDF 文件被拒绝", async () => {
    const service = buildService();
    await expect(
      service.uploadPdf({ filename: "image.png" }),
    ).rejects.toThrow();
  });

  // 验证登录后上传图片登记 user_image 来源并携带用户ID
  it("登录用户上传图片登记 user_image 与用户ID", async () => {
    const uploadFile = jest.fn().mockResolvedValue("https://oss/pic/a.png");
    const register = jest.fn().mockResolvedValue(true);
    const service = buildService({
      oss: { uploadFile, deleteObjects: jest.fn() },
      ledger: { register },
      cls: { get: jest.fn().mockReturnValue(42) },
    });
    const file = {
      filename: "a.png",
      toBuffer: jest.fn().mockResolvedValue(Buffer.from("img")),
    };

    await service.uploadImage(file);

    expect(register).toHaveBeenCalledWith(
      expect.objectContaining({ source: "user_image", uploaderUserId: 42 }),
    );
  });

  // 验证匿名上传图片登记 public_image 且不携带用户ID
  it("匿名上传图片登记 public_image 且用户ID为空", async () => {
    const uploadFile = jest.fn().mockResolvedValue("https://oss/pic/a.png");
    const register = jest.fn().mockResolvedValue(true);
    const service = buildService({
      oss: { uploadFile, deleteObjects: jest.fn() },
      ledger: { register },
      cls: { get: jest.fn().mockReturnValue(undefined) },
    });
    const file = {
      filename: "a.png",
      toBuffer: jest.fn().mockResolvedValue(Buffer.from("img")),
    };

    await service.uploadPublicImage(file);

    expect(register).toHaveBeenCalledWith(
      expect.objectContaining({ source: "public_image", uploaderUserId: null }),
    );
  });

  // 验证账本写入失败时回滚删除 OSS 对象并抛出异常
  it("账本写入失败时回滚删除 OSS 对象", async () => {
    const uploadFile = jest.fn().mockResolvedValue("https://oss/pic/a.png");
    const deleteObjects = jest.fn().mockResolvedValue(1);
    const register = jest.fn().mockRejectedValue(new Error("db down"));
    const service = buildService({
      oss: { uploadFile, deleteObjects },
      ledger: { register },
    });
    const file = {
      filename: "a.png",
      toBuffer: jest.fn().mockResolvedValue(Buffer.from("img")),
    };

    await expect(service.uploadImage(file)).rejects.toThrow();
    expect(deleteObjects).toHaveBeenCalledWith([
      expect.stringMatching(/^pic\//),
    ]);
  });

  // 验证 CLS 缺失时当前用户为 null，不抛异常
  it("CLS 上下文缺失时匿名上传仍可登记", async () => {
    const uploadFile = jest.fn().mockResolvedValue("https://oss/pic/a.png");
    const register = jest.fn().mockResolvedValue(true);
    const service = buildService({
      oss: { uploadFile, deleteObjects: jest.fn() },
      ledger: { register },
    });
    const file = {
      filename: "a.png",
      toBuffer: jest.fn().mockResolvedValue(Buffer.from("img")),
    };

    await service.uploadPublicImage(file);

    expect(register).toHaveBeenCalledWith(
      expect.objectContaining({ uploaderUserId: null }),
    );
  });
});

describe("UploadService 补充", () => {
  // 构造可配置上传目录与体积上限的服务实例
  function buildDetailed(opts: {
    uploadDir: string;
    oss?: Record<string, unknown>;
    ledger?: Record<string, unknown>;
    cls?: Record<string, unknown>;
    maxSize?: number;
  }): { service: UploadService; logger: Record<string, jest.Mock> } {
    const config = {
      get: jest.fn((key: string) => {
        if (key === "files.upload") return opts.uploadDir;
        if (key === "files.max_size") return opts.maxSize;
        return undefined;
      }),
    };
    const logger = {
      info: jest.fn(),
      error: jest.fn(),
      warning: jest.fn(),
    };
    const oss = opts.oss ?? {
      uploadFile: jest.fn().mockResolvedValue("https://oss/pic/x.png"),
      deleteObjects: jest.fn().mockResolvedValue(1),
    };
    const ledger = opts.ledger ?? {
      register: jest.fn().mockResolvedValue(true),
    };
    const cls = opts.cls ?? { get: jest.fn() };
    const service = new UploadService(
      oss as never,
      config as never,
      logger as never,
      ledger as never,
      cls as never,
    );
    return { service, logger };
  }

  // 验证缺少文件对象时返回 400
  it("缺少文件对象时返回 400", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service } = buildDetailed({ uploadDir: tempDir });
      await expect(
        (
          service as unknown as {
            saveFileToTemp: (
              file: unknown,
              filename: string,
              allowExt?: string[],
            ) => Promise<string>;
          }
        ).saveFileToTemp(undefined, "a.png", [".png"]),
      ).rejects.toMatchObject({ status: 400 });
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证上传图片不支持的扩展名被拒绝
  it("图片扩展名不在白名单时返回 400", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service, logger } = buildDetailed({ uploadDir: tempDir });
      await expect(
        service.uploadImage({
          filename: "notes.txt",
          toBuffer: jest.fn().mockResolvedValue(Buffer.from("x")),
        }),
      ).rejects.toMatchObject({ status: 400 });
      expect(logger.error).toHaveBeenCalled();
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证上传图片缺少 filename 时按默认扩展名处理但扩展名校验拒绝
  it("缺少文件名时默认扩展名仍被白名单拒绝", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service } = buildDetailed({ uploadDir: tempDir });
      await expect(
        service.uploadImage({
          toBuffer: jest.fn().mockResolvedValue(Buffer.from("x")),
        }),
      ).rejects.toMatchObject({ status: 400 });
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证流式文件上传成功并删除临时文件
  it("流式文件上传成功并清理临时文件", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const uploadFile = jest.fn().mockResolvedValue("https://oss/pic/x.png");
      const { service } = buildDetailed({
        uploadDir: tempDir,
        oss: { uploadFile, deleteObjects: jest.fn() },
      });
      const stream = Object.assign(Readable.from([Buffer.from("png-data")]), {
        truncated: false,
      });

      const result = await service.uploadImage({
        filename: "photo.png",
        file: stream,
      } as never);

      expect(result.originalFilename).toBe("photo.png");
      expect(result.ossFilename).toMatch(/\.png$/);
      expect(result.ossUrl).toBe("https://oss/pic/x.png");
      expect(fs.readdirSync(tempDir)).toEqual([]);
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证超限文件流被拒绝并清理临时文件
  it("文件流标记超限时返回 413 并清理", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service, logger } = buildDetailed({
        uploadDir: tempDir,
        maxSize: 2,
      });
      const stream = Object.assign(Readable.from([Buffer.from("data")]), {
        truncated: true,
      });

      await expect(
        service.uploadImage({ filename: "big.png", file: stream } as never),
      ).rejects.toMatchObject({ status: 413 });
      expect(logger.error).toHaveBeenCalledWith(expect.stringContaining("2"));
      expect(fs.readdirSync(tempDir)).toEqual([]);
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证未配置体积上限时使用默认值
  it("未配置体积上限时使用默认值", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service, logger } = buildDetailed({ uploadDir: tempDir });
      const stream = Object.assign(Readable.from([Buffer.from("data")]), {
        truncated: true,
      });

      await expect(
        service.uploadImage({ filename: "big.png", file: stream } as never),
      ).rejects.toMatchObject({ status: 413 });
      expect(logger.error).toHaveBeenCalledWith(expect.stringContaining("5"));
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证既无文件流也无 toBuffer 时返回 422
  it("既无文件流也无 toBuffer 时返回 422", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service } = buildDetailed({ uploadDir: tempDir });
      await expect(
        service.uploadImage({ filename: "a.png" }),
      ).rejects.toMatchObject({ status: 422 });
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证 PDF 使用自定义文件名上传并登记 admin_pdf 来源
  it("PDF 自定义文件名上传登记 admin_pdf", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const uploadFile = jest.fn().mockResolvedValue("https://oss/pdf/x.pdf");
      const register = jest.fn().mockResolvedValue(true);
      const { service } = buildDetailed({
        uploadDir: tempDir,
        oss: { uploadFile, deleteObjects: jest.fn() },
        ledger: { register },
      });

      const result = await service.uploadPdf(
        {
          filename: "doc.PDF",
          toBuffer: jest.fn().mockResolvedValue(Buffer.from("pdf")),
        },
        "custom-name",
      );

      expect(result).toMatchObject({
        originalFilename: "doc.PDF",
        ossFilename: "custom-name.pdf",
        ossUrl: "https://oss/pdf/x.pdf",
      });
      expect(register).toHaveBeenCalledWith(
        expect.objectContaining({
          ossKey: "pdf/custom-name.pdf",
          source: "admin_pdf",
          prefixType: "pdf",
        }),
      );
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证 PDF 未指定自定义文件名时使用 UUID 命名
  it("PDF 默认使用 UUID 命名", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const { service } = buildDetailed({ uploadDir: tempDir });

      const result = await service.uploadPdf({
        toBuffer: jest.fn().mockResolvedValue(Buffer.from("pdf")),
      });

      expect(result.originalFilename).toBe("document.pdf");
      expect(result.ossFilename).toMatch(/^[0-9a-f-]{36}\.pdf$/);
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证账本失败且回滚失败时抛出 500 并记录两次错误日志
  it("账本失败且回滚失败时记录日志", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const deleteObjects = jest
        .fn()
        .mockRejectedValue("rollback-string-error");
      const register = jest.fn().mockRejectedValue("ledger-string-error");
      const { service, logger } = buildDetailed({
        uploadDir: tempDir,
        oss: {
          uploadFile: jest.fn().mockResolvedValue("https://oss/internal/a"),
          deleteObjects,
        },
        ledger: { register },
      });

      await expect(
        service.uploadFile("a.txt", "articles/a.txt"),
      ).rejects.toMatchObject({ status: 500 });

      expect(deleteObjects).toHaveBeenCalledWith(["articles/a.txt"]);
      expect(logger.error).toHaveBeenCalledTimes(2);
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });

  // 验证临时文件已被删除时清理阶段只记录警告
  it("临时文件清理失败只记录警告", async () => {
    const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "upload-test-"));
    try {
      const uploadFile = jest.fn(async (localPath: string) => {
        fs.unlinkSync(localPath);
        return "https://oss/pic/x.png";
      });
      const { service, logger } = buildDetailed({
        uploadDir: tempDir,
        oss: { uploadFile, deleteObjects: jest.fn() },
      });

      await expect(
        service.uploadImage({
          filename: "a.png",
          toBuffer: jest.fn().mockResolvedValue(Buffer.from("x")),
        }),
      ).resolves.toMatchObject({ ossUrl: "https://oss/pic/x.png" });
      expect(logger.warning).toHaveBeenCalled();
    } finally {
      fs.rmSync(tempDir, { recursive: true, force: true });
    }
  });
});
