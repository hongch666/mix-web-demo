import { Injectable } from "@nestjs/common";
import { Defaults, Messages, RedisKeys } from "src/common/constants";
import { ApiResponse, success } from "src/common/utils";
import { RedisService } from "src/module/common/redis";
import { WECHAT_TRANSITION } from "src/module/integration/wechat/wechat.state";

/** Redis 自检结果，逐项给出命令执行结果或原始错误 */
export interface RedisDiagnostic {
  /** ioredis 客户端当前状态，ready 表示连接可用 */
  clientStatus: string;
  /** PING 命令结果，ok 表示命令通路正常 */
  ping: string;
  /** 基础 EVAL 命令结果，权限不足时返回 NOPERM 等原始错误 */
  evalBasic: string;
  /** 微信扫码状态机脚本执行结果，脚本异常时返回原始错误 */
  evalWechat: string;
}

/**
 * 测试服务
 *
 * 提供测试接口的示例数据组装与 Redis 连通性自检
 */
@Injectable()
export class TestService {
  /**
   * 注入 Redis 服务用于自检
   */
  constructor(private readonly redis: RedisService) {}

  /**
   * 获取 NestJS 服务欢迎信息示例值
   */
  async getWelcomeMessage(): Promise<ApiResponse<string>> {
    return success(Messages.TEST_WELCOME);
  }

  /**
   * 依次执行连接状态、PING、基础脚本与微信状态机脚本自检，命令失败时返回原始错误
   */
  async diagnoseRedis(): Promise<ApiResponse<RedisDiagnostic>> {
    const client = this.redis.getClient();
    const clientStatus: string = client?.status ?? "null";
    if (!client || clientStatus !== "ready") {
      const skipped: string = Messages.REDIS_DIAGNOSTIC_CLIENT_NOT_READY;
      return success({
        clientStatus,
        ping: skipped,
        evalBasic: skipped,
        evalWechat: skipped,
      });
    }
    return success({
      clientStatus,
      ping: await this.probe(() => client.ping()),
      evalBasic: await this.probe(() => client.eval("return 1", 0)),
      evalWechat: await this.probe(() =>
        client.eval(
          WECHAT_TRANSITION,
          1,
          RedisKeys.WECHAT_QRCODE_TICKET(Defaults.WECHAT_DIAGNOSTIC_SCENE),
          "poll",
          "",
          "",
          0,
        ),
      ),
    });
  }

  /**
   * 执行单条 Redis 命令，成功返回 ok，失败返回原始错误消息
   */
  private async probe(action: () => Promise<unknown>): Promise<string> {
    try {
      await action();
      return Messages.REDIS_DIAGNOSTIC_OK;
    } catch (error: unknown) {
      return error instanceof Error ? error.message : String(error);
    }
  }
}
