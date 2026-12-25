import { BusinessException } from "src/common/exceptions";
import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { UploadGrpcRegistrar } from "./upload.grpc";
import type { UploadService } from "./upload.service";

describe("UploadGrpcRegistrar", () => {
  it("UploadFile 校验下划线入参并调用上传服务返回链接", async () => {
    const uploadService = {
      uploadFile: jest
        .fn()
        .mockResolvedValue("https://oss.example.com/docs/a.docx"),
    };
    const registry = new GrpcHandlerRegistry();
    new UploadGrpcRegistrar(
      uploadService as unknown as UploadService,
      registry,
    );
    const registration = registry.get(
      "UploadFile",
      "nestjs.file.FileInternalService",
    );
    expect(registration).toBeDefined();

    await expect(
      registration?.handler(
        {},
        { local_file: "/tmp/a.docx", oss_file: "docs/a.docx" },
      ),
    ).resolves.toBe("https://oss.example.com/docs/a.docx");
    expect(uploadService.uploadFile).toHaveBeenCalledWith(
      "/tmp/a.docx",
      "docs/a.docx",
    );
  });

  it("UploadFile 入参不合法时抛出 400 且不调用业务服务", async () => {
    const uploadService = { uploadFile: jest.fn() };
    const registry = new GrpcHandlerRegistry();
    new UploadGrpcRegistrar(
      uploadService as unknown as UploadService,
      registry,
    );
    const handler = registry.get("UploadFile")?.handler;

    await expect(
      handler?.({}, { local_file: "", oss_file: "docs/a.docx" }),
    ).rejects.toBeInstanceOf(BusinessException);
    expect(uploadService.uploadFile).not.toHaveBeenCalled();
  });
});
