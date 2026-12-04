jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));

import { ConfigService } from "@nestjs/config";
import { SpringClientService } from "src/module/common/client";
import { RedisService } from "src/module/common/redis";
import type { WechatMiniProgramClient } from "./wechat.client";
import { WechatService } from "./wechat.service";

describe("WechatService", () => {
  const makeService = () => {
    const cache = {
      status: "ready",
      ping: jest.fn().mockResolvedValue("PONG"),
      set: jest.fn().mockResolvedValue("OK"),
      get: jest.fn().mockResolvedValue('{"status":"pending"}'),
      eval: jest.fn(),
    };
    const spring = {
      findOrCreateWechatUser: jest
        .fn()
        .mockResolvedValue({ data: { id: 42, name: "微信用户" } }),
      createWechatTokenTicket: jest
        .fn()
        .mockResolvedValue({ data: { ticket: "exchange-ticket" } }),
    };
    const client = {
      credentials: jest.fn(),
      code2Session: jest.fn().mockResolvedValue("test-openid"),
    };
    const service = new WechatService(
      new ConfigService(),
      { getClient: () => cache } as unknown as RedisService,
      spring as unknown as SpringClientService,
      client as unknown as WechatMiniProgramClient,
    );
    return { service, cache, spring, client };
  };

  const dto = {
    scene: "test-scene",
    confirmToken: "valid-token",
    action: "confirm" as const,
  };

  it("返回独立的预览场景值，网页凭证轮询才命中原会话", async () => {
    const { service, cache } = makeService();
    const result = await service.createQrcode();
    expect(result).toMatchObject({
      mode: "preview",
      qrcode: null,
      expiresIn: 300,
    });
    expect(result.scene).toMatch(/^[a-f0-9]{32}$/);
    expect(result.ticket).not.toBe(result.scene);
    cache.eval
      .mockResolvedValueOnce('{"status":"pending"}')
      .mockResolvedValueOnce(null);
    await expect(service.getQrcodeStatus(result.ticket)).resolves.toEqual({
      status: "pending",
    });
    await expect(service.getQrcodeStatus(result.scene!)).resolves.toEqual({
      status: "expired",
    });
    expect(cache.eval.mock.calls[0][2]).toBe(cache.set.mock.calls[0][0]);
    expect(cache.eval.mock.calls[1][2]).not.toBe(cache.set.mock.calls[0][0]);
  });

  it("Redis 不可用时返回 503", async () => {
    const { service, cache } = makeService();
    cache.status = "end";
    await expect(service.createQrcode()).rejects.toMatchObject({ status: 503 });
  });

  it("扫码请求只更新待确认身份和过期时间", async () => {
    const { service, cache, spring, client } = makeService();
    cache.eval.mockResolvedValue("80");
    const result = await service.createMiniProgramSession({
      scene: dto.scene,
      code: "wx-code",
    });
    expect(result.expiresIn).toBe(80);
    expect(client.code2Session).toHaveBeenCalledWith("wx-code");
    expect(cache.eval).toHaveBeenCalledWith(
      expect.any(String),
      1,
      "wechat:qrcode:ticket:test-scene",
      "scan",
      result.confirmToken,
      "test-openid",
      120,
    );
    expect(spring.findOrCreateWechatUser).not.toHaveBeenCalled();
  });

  it("取消后不调用 Spring", async () => {
    const { service, cache, spring } = makeService();
    cache.eval.mockResolvedValue("cancelled");
    await service.confirmLogin({ ...dto, action: "cancel" });
    expect(spring.findOrCreateWechatUser).not.toHaveBeenCalled();
  });

  it("重复确认只签发一张票据", async () => {
    const { service, cache, spring } = makeService();
    cache.eval
      .mockResolvedValueOnce("test-openid")
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce("ok");
    const [first, second] = await Promise.allSettled([
      service.confirmLogin(dto),
      service.confirmLogin(dto),
    ]);
    expect(first.status).toBe("fulfilled");
    expect(second).toMatchObject({
      status: "rejected",
      reason: { status: 401 },
    });
    expect(spring.createWechatTokenTicket).toHaveBeenCalledTimes(1);
  });

  it("Spring 缺少票据时恢复待确认状态并返回 502", async () => {
    const { service, cache, spring } = makeService();
    cache.eval.mockResolvedValueOnce("test-openid").mockResolvedValueOnce("ok");
    spring.createWechatTokenTicket.mockResolvedValue({ data: {} });
    await expect(service.confirmLogin(dto)).rejects.toMatchObject({
      status: 502,
    });
    expect(cache.eval.mock.calls[1].slice(3, 5)).toEqual([
      "rollback",
      dto.confirmToken,
    ]);
  });
});
