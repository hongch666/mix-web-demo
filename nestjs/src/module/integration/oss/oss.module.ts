import { ConfigModule, ConfigService } from "@nestjs/config";
import { Module, Provider } from "@nestjs/common";
import type OSS from "ali-oss";
import type { OssClient } from "./oss.interface";
import { detectOssRuntime, OssService } from "./oss.service";
import { OSS_CLIENT, OSS_RUNTIME } from "./oss.tokens";
import type { OssRuntime } from "./oss.tokens";

const ossClientProvider: Provider = {
  provide: OSS_CLIENT,
  inject: [ConfigService],
  useFactory: async (
    configService: ConfigService,
  ): Promise<OssClient | null> => {
    const config: Record<string, unknown> =
      configService.get<Record<string, unknown>>("oss") ?? {};
    const accessKeyId: string | undefined =
      (config["access_key_id"] as string) || (config["accessKeyId"] as string);
    const accessKeySecret: string | undefined =
      (config["access_key_secret"] as string) ||
      (config["accessKeySecret"] as string);
    const bucketName: string =
      (config["bucket_name"] as string) || (config["bucketName"] as string);
    const endpoint: string = (config["endpoint"] as string) || "";
    if (!accessKeyId || !accessKeySecret || !bucketName || !endpoint) {
      return null;
    }
    const { default: AliOss } = await import("ali-oss");
    const client: OSS = new AliOss({
      accessKeyId,
      accessKeySecret,
      bucket: bucketName,
      endpoint,
      secure: true,
      enableProxy: true,
    });
    // ali-oss 未提供与 OssClient 对齐的类型声明，实例运行时具备 put/list/deleteMulti，这里显式收窄
    return client as unknown as OssClient;
  },
};

const ossRuntimeProvider: Provider = {
  provide: OSS_RUNTIME,
  useFactory: (): OssRuntime => detectOssRuntime(),
};

/**
 * OSS 对象存储模块，基于配置创建阿里云 OSS 客户端并注册导出 OssService
 */
@Module({
  imports: [ConfigModule],
  providers: [ossClientProvider, ossRuntimeProvider, OssService],
  exports: [OssService],
})
export class OssModule {}
