// uuid 只被 RedisService 的分布式锁使用，替换实现避免测试加载 ESM 版 uuid
jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));

import type { RedisService } from "src/module/common/redis";
import { TestService } from "./test.service";

describe("TestService", () => {
  const makeService = (client: unknown): TestService =>
    new TestService({
      getClient: () => client,
    } as unknown as RedisService);

  // 验证欢迎信息接口的返回值
  it("返回欢迎信息", async () => {
    const result = await makeService(null).getWelcomeMessage();
    expect(result.code).toBe(200);
    expect(result.data).toBeDefined();
  });

  // 验证客户端未就绪时自检不执行命令
  it("客户端未就绪时跳过自检命令", async () => {
    const result = await makeService({
      status: "reconnecting",
    }).diagnoseRedis();
    expect(result.data?.clientStatus).toBe("reconnecting");
    expect(result.data?.evalWechat).toContain("未就绪");
  });

  // 验证命令正常时自检返回成功标记
  it("命令全部成功时返回 ok", async () => {
    const client = {
      status: "ready",
      ping: jest.fn().mockResolvedValue("PONG"),
      eval: jest.fn().mockResolvedValue(1),
    };
    const result = await makeService(client).diagnoseRedis();
    expect(result.data).toEqual({
      clientStatus: "ready",
      ping: "ok",
      evalBasic: "ok",
      evalWechat: "ok",
    });
  });

  // 验证脚本执行失败时原样返回 Redis 错误
  it("脚本失败时返回原始错误", async () => {
    const client = {
      status: "ready",
      ping: jest.fn().mockResolvedValue("PONG"),
      eval: jest
        .fn()
        .mockResolvedValueOnce(1)
        .mockRejectedValueOnce(
          new Error("NOPERM this user has no permissions to run 'eval'"),
        ),
    };
    const result = await makeService(client).diagnoseRedis();
    expect(result.data?.evalBasic).toBe("ok");
    expect(result.data?.evalWechat).toContain("NOPERM");
  });
});
