jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));

import { ConfigService } from "@nestjs/config";
import type { ClsService } from "nestjs-cls";
import { SpringClientService } from "src/module/common/client";
import { LoggerService } from "src/module/common/logger";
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
      bindWechatAccount: jest.fn().mockResolvedValue({ code: 200 }),
      findOrCreateWechatUser: jest
        .fn()
        .mockResolvedValue({ data: { id: 42, name: "微信用户" } }),
      createWechatTokenTicket: jest
        .fn()
        .mockResolvedValue({ data: { ticket: "exchange-ticket" } }),
      exchangeWechatToken: jest.fn().mockResolvedValue({
        data: { access_token: "test-access", refresh_token: "test-refresh" },
      }),
    };
    const client = {
      credentials: jest.fn(),
      code2Session: jest.fn().mockResolvedValue("test-openid"),
      exchangeIdentity: jest.fn().mockResolvedValue({
        openid: "test-openid",
        unionid: "test-unionid",
      }),
    };
    const cls = { get: jest.fn() };
    const service = new WechatService(
      new ConfigService(),
      { getClient: () => cache } as unknown as RedisService,
      spring as unknown as SpringClientService,
      client as unknown as WechatMiniProgramClient,
      cls as unknown as ClsService,
      { error: jest.fn() } as unknown as LoggerService,
    );
    return { service, cache, spring, client, cls };
  };

  const dto = {
    scene: "test-scene",
    confirmToken: "valid-token",
    action: "confirm" as const,
  };

  const loginClaim = JSON.stringify({
    status: "confirming",
    openId: "test-openid",
  });
  const bindClaim = JSON.stringify({
    status: "confirming",
    openId: "test-openid",
    intent: "bind",
    userId: 12,
  });

  it("独立登录提交微信身份并返回 Spring JWT，无需扫码状态", async () => {
    const { service, cache, spring, client } = makeService();
    await expect(service.directLogin("wx-code")).resolves.toEqual({
      access_token: "test-access",
      refresh_token: "test-refresh",
    });
    expect(client.exchangeIdentity).toHaveBeenCalledWith("wx-code");
    expect(spring.findOrCreateWechatUser).toHaveBeenCalledWith(
      expect.objectContaining({
        provider_user_id: "test-openid",
        provider_data: '{"unionid":"test-unionid"}',
      }),
    );
    expect(spring.exchangeWechatToken).toHaveBeenCalledWith("exchange-ticket");
    expect(cache.eval).not.toHaveBeenCalled();
  });

  it("微信拒绝 code 时不创建本站会话", async () => {
    const { service, spring, client } = makeService();
    const error = new Error("微信凭证已失效");
    client.exchangeIdentity.mockRejectedValueOnce(error);
    await expect(service.directLogin("expired-code")).rejects.toBe(error);
    expect(spring.findOrCreateWechatUser).not.toHaveBeenCalled();
    expect(spring.exchangeWechatToken).not.toHaveBeenCalled();
  });

  it("绑定出码缺少登录会话时返回 401", async () => {
    const { service, cache, cls } = makeService();
    cls.get.mockReturnValueOnce(12);
    await expect(service.createQrcode(undefined, "bind")).rejects.toMatchObject(
      {
        status: 401,
      },
    );
    expect(cache.set).not.toHaveBeenCalled();
  });

  it("绑定出码只记录请求上下文里的发起者", async () => {
    const { service, cache, cls } = makeService();
    cls.get.mockReturnValueOnce(12).mockReturnValueOnce("test-session");
    await service.createQrcode("/profile", "bind");
    expect(JSON.parse(cache.set.mock.calls[0][1])).toEqual({
      status: "pending",
      redirect: "/",
      intent: "bind",
      userId: 12,
    });
  });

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
    expect(JSON.parse(cache.set.mock.calls[0][1])).toEqual({
      status: "pending",
      redirect: "/",
    });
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
    expect(result).toMatchObject({ expiresIn: 80, intent: "login" });
    expect(client.code2Session).toHaveBeenCalledWith("wx-code");
    expect(cache.eval).toHaveBeenCalledWith(
      expect.any(String),
      1,
      "wechat:qrcode:ticket:test-scene",
      "scan",
      result.confirmToken,
      "test-openid",
      120,
      expect.any(Number),
    );
    // 当前时间由应用侧传入，避免脚本调用非确定性的 TIME
    const passedNow = cache.eval.mock.calls[0][7] as number;
    expect(Math.abs(passedNow - Math.floor(Date.now() / 1000))).toBeLessThan(5);
    expect(spring.findOrCreateWechatUser).not.toHaveBeenCalled();
  });

  it("小程序扫码后收到服务端保存的绑定用途", async () => {
    const { service, cache } = makeService();
    cache.get.mockResolvedValue(
      '{"status":"pending","intent":"bind","userId":12}',
    );
    cache.eval.mockResolvedValue("80");
    await expect(
      service.createMiniProgramSession({ scene: dto.scene, code: "wx-code" }),
    ).resolves.toMatchObject({ intent: "bind", expiresIn: 80 });
  });

  it("确认绑定只向 Spring 提交发起账号和扫码身份", async () => {
    const { service, cache, spring } = makeService();
    cache.eval.mockResolvedValueOnce(bindClaim).mockResolvedValueOnce("ok");
    await service.confirmLogin(dto);
    expect(spring.bindWechatAccount).toHaveBeenCalledTimes(1);
    expect(spring.bindWechatAccount).toHaveBeenCalledWith(
      12,
      expect.objectContaining({ provider_user_id: "test-openid" }),
    );
    expect(spring.findOrCreateWechatUser).not.toHaveBeenCalled();
    expect(spring.createWechatTokenTicket).not.toHaveBeenCalled();
    expect(cache.eval.mock.calls[1].slice(3, 5)).toEqual([
      "bind",
      dto.confirmToken,
    ]);
  });

  it.each([
    [409, "conflict"],
    [502, "oauth_failed"],
  ])("绑定失败返回 %i 并保存轮询失败原因", async (status, reason) => {
    const { service, cache, spring } = makeService();
    cache.eval.mockResolvedValueOnce(bindClaim).mockResolvedValueOnce("ok");
    if (status === 409) {
      spring.bindWechatAccount.mockResolvedValue({ code: status });
    } else {
      spring.bindWechatAccount.mockRejectedValue(new Error("服务不可用"));
    }
    await expect(service.confirmLogin(dto)).rejects.toMatchObject({ status });
    expect(cache.eval.mock.calls[1].slice(3, 6)).toEqual([
      "fail",
      dto.confirmToken,
      reason,
    ]);
  });

  it("绑定载荷缺少发起用户时终止确认并保存失败状态", async () => {
    const { service, cache, spring } = makeService();
    cache.eval
      .mockResolvedValueOnce(
        '{"status":"confirming","intent":"bind","openId":"test-openid"}',
      )
      .mockResolvedValueOnce("ok");
    await expect(service.confirmLogin(dto)).rejects.toMatchObject({
      status: 401,
    });
    expect(cache.eval.mock.calls[1].slice(3, 6)).toEqual([
      "fail",
      dto.confirmToken,
      "oauth_failed",
    ]);
    expect(spring.bindWechatAccount).not.toHaveBeenCalled();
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
      .mockResolvedValueOnce(loginClaim)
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
    cache.eval.mockResolvedValueOnce(loginClaim).mockResolvedValueOnce("ok");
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
