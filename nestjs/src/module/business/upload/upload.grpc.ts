import { Injectable, ValidationPipe } from "@nestjs/common";
import {
  createGrpcValidationPipe,
  GrpcHandlerRegistry,
} from "src/module/common/grpc";
import { UploadDto } from "./dto/upload.dto";
import { UploadService } from "./upload.service";

/**
 * 文件上传 gRPC 注册器，把本地文件上传 RPC 映射到现有上传服务并返回 OSS 访问链接
 */
@Injectable()
export class UploadGrpcRegistrar {
  private readonly validationPipe: ValidationPipe = createGrpcValidationPipe();

  /**
   * 构造并注册本地文件上传内部 RPC 处理器
   */
  constructor(
    private readonly uploadService: UploadService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "UploadFile",
      async (_params, body) => {
        const dto = (await this.validationPipe.transform(body, {
          type: "body",
          metatype: UploadDto,
          data: undefined,
        })) as UploadDto;
        return await this.uploadService.uploadFile(dto.localFile, dto.ossFile);
      },
      undefined,
      "nestjs.file.FileInternalService",
    );
  }
}
