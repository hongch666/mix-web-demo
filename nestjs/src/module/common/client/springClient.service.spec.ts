import type { GrpcClientService } from "src/module/common/grpc";
import { SpringClientService } from "./springClient.service";

/* eslint-disable @typescript-eslint/no-explicit-any */

// 用假的 NacosService 与 gRPC 客户端构造被测服务：默认 gRPC 开关关闭，保持纯 HTTP 分支断言
function createService(
  call: jest.Mock = jest.fn().mockResolvedValue({}),
  grpcOverrides: Record<string, unknown> = {},
) {
  const grpcClient = {
    isClientEnabled: jest.fn().mockReturnValue(false),
    callJson: jest.fn(),
    ...grpcOverrides,
  };
  const service = new SpringClientService(
    { call } as any,
    grpcClient as unknown as GrpcClientService,
  );
  return { service, call, grpcClient };
}

describe("SpringClientService", () => {
  it("验证 getUserById 把调用委托给 Nacos 并原样返回其响应", async () => {
    const call = jest.fn().mockResolvedValue({ id: 7 });
    const { service } = createService(call);
    await expect(service.getUserById(7)).resolves.toEqual({ id: 7 });
    expect(call).toHaveBeenCalled();
  });

  describe("请求构造", () => {
    // serviceName / method / path / body / queryParams 是与 Spring 内部接口的契约，逐个固定
    const cases: {
      name: string;
      invoke: (service: SpringClientService) => Promise<unknown>;
      expected: Record<string, unknown>;
    }[] = [
      {
        name: "getUserById 按 /users/internal/{id} 发起 GET",
        invoke: (service) => service.getUserById(7),
        expected: {
          serviceName: "spring",
          method: "GET",
          path: "/users/internal/7",
        },
      },
      {
        name: "getUserByIds 按 /users/internal/batch 发起 POST 并透传 ids",
        invoke: (service) => service.getUserByIds([1, 2]),
        expected: {
          serviceName: "spring",
          method: "POST",
          path: "/users/internal/batch",
          body: { ids: [1, 2] },
        },
      },
      {
        name: "getUsersByName 按 /users/internal/by-name 发起 GET 并透传 name",
        invoke: (service) => service.getUsersByName("alice"),
        expected: {
          serviceName: "spring",
          method: "GET",
          path: "/users/internal/by-name",
          queryParams: { name: "alice" },
        },
      },
      {
        name: "findOrCreateGithubUser 按 /users/internal/github-user 发起 POST 并透传 dto",
        invoke: (service) => service.findOrCreateGithubUser({ login: "alice" }),
        expected: {
          serviceName: "spring",
          method: "POST",
          path: "/users/internal/github-user",
          acceptedBusinessStatuses: [409],
          body: { login: "alice" },
        },
      },
      {
        name: "isAdminUser 按 /users/internal/is-admin/{id} 发起 GET",
        invoke: (service) => service.isAdminUser(7),
        expected: {
          serviceName: "spring",
          method: "GET",
          path: "/users/internal/is-admin/7",
        },
      },
      {
        name: "createTokenTicket 按 /users/internal/github/token-ticket 发起 POST",
        invoke: (service) => service.createTokenTicket(7, "alice"),
        expected: {
          serviceName: "spring",
          method: "POST",
          path: "/users/internal/github/token-ticket",
          body: { user_id: 7, username: "alice" },
          headers: { "X-Username": "alice" },
        },
      },
      {
        name: "getArticleById 按 /articles/internal/{id} 发起 GET",
        invoke: (service) => service.getArticleById(3),
        expected: {
          serviceName: "spring",
          method: "GET",
          path: "/articles/internal/3",
        },
      },
      {
        name: "exchangeWechatToken 使用内部接口兑换微信登录票据",
        invoke: (service) => service.exchangeWechatToken("test-ticket"),
        expected: {
          serviceName: "spring",
          method: "POST",
          path: "/users/internal/wechat-miniprogram/token",
          body: { ticket: "test-ticket" },
        },
      },
      {
        name: "getArticleByIds 按 /articles/internal/batch 发起 POST 并透传 ids",
        invoke: (service) => service.getArticleByIds([3, 4]),
        expected: {
          serviceName: "spring",
          method: "POST",
          path: "/articles/internal/batch",
          body: { ids: [3, 4] },
        },
      },
      {
        name: "getArticlesByTitle 按 /articles/internal/by-title 发起 GET 并透传 title",
        invoke: (service) => service.getArticlesByTitle("Go"),
        expected: {
          serviceName: "spring",
          method: "GET",
          path: "/articles/internal/by-title",
          queryParams: { title: "Go" },
        },
      },
    ];

    for (const testCase of cases) {
      it(`验证 ${testCase.name}`, async () => {
        const { service, call } = createService();

        await testCase.invoke(service);

        expect(call).toHaveBeenCalledTimes(1);
        expect(call).toHaveBeenCalledWith(testCase.expected);
      });
    }
  });

  describe("createTokenTicket 的用户名清洗", () => {
    // X-Username 只允许可打印 ASCII：非 ASCII 必须剥离，body 里保留原文
    const cases: { name: string; username: string; wantHeader: string }[] = [
      { name: "可打印 ASCII 原样保留", username: "alice", wantHeader: "alice" },
      { name: "首尾空白被去除", username: "  alice  ", wantHeader: "alice" },
      {
        name: "中文等非 ASCII 字符被剥离",
        username: "张三 zhangsan",
        wantHeader: "zhangsan",
      },
      { name: "全为非 ASCII 时请求头为空", username: "张三", wantHeader: "" },
    ];

    for (const testCase of cases) {
      it(`验证 ${testCase.name}`, async () => {
        const { service, call } = createService();

        await service.createTokenTicket(7, testCase.username);

        expect(call).toHaveBeenCalledWith({
          serviceName: "spring",
          method: "POST",
          path: "/users/internal/github/token-ticket",
          body: { user_id: 7, username: testCase.username },
          headers: { "X-Username": testCase.wantHeader },
        });
      });
    }
  });

  describe("返回值与异常透传", () => {
    it("验证 extractData 取统一响应里的 data 字段", () => {
      expect(
        SpringClientService.extractData<{ id: number }>({
          code: 200,
          data: { id: 7 },
        }),
      ).toEqual({ id: 7 });
    });

    it("验证 Nacos 调用失败时原样抛出错误", async () => {
      const { service } = createService(
        jest.fn().mockRejectedValue(new Error("spring unavailable")),
      );

      await expect(service.getUserById(7)).rejects.toThrow(
        "spring unavailable",
      );
    });
  });

  describe("gRPC 优先分支映射", () => {
    const grpcCases: {
      rpcName: string;
      params?: Record<string, unknown>;
      body?: unknown;
      idempotent: boolean;
      acceptedHttpStatuses?: number[];
      headers?: Record<string, string>;
      invoke: (service: SpringClientService) => Promise<unknown>;
    }[] = [
      {
        rpcName: "GetUserById",
        params: { id: 7 },
        idempotent: true,
        invoke: (s) => s.getUserById(7),
      },
      {
        rpcName: "GetUsersByIds",
        body: { ids: [1, 2] },
        idempotent: true,
        invoke: (s) => s.getUserByIds([1, 2]),
      },
      {
        rpcName: "GetUsersByName",
        params: { name: "alice" },
        idempotent: true,
        invoke: (s) => s.getUsersByName("alice"),
      },
      {
        rpcName: "FindOrCreateGithubUser",
        body: { login: "alice" },
        idempotent: false,
        acceptedHttpStatuses: [409],
        invoke: (s) => s.findOrCreateGithubUser({ login: "alice" }),
      },
      {
        rpcName: "FindOrCreateGoogleUser",
        body: { sub: "g-1" },
        idempotent: false,
        acceptedHttpStatuses: [409],
        invoke: (s) => s.findOrCreateGoogleUser({ sub: "g-1" }),
      },
      {
        rpcName: "BindGithubAccount",
        body: { user_id: 7, identity: { sub: "gh" } },
        idempotent: false,
        acceptedHttpStatuses: [409],
        invoke: (s) => s.bindOAuthAccount("github", 7, { sub: "gh" }),
      },
      {
        rpcName: "BindGoogleAccount",
        body: { user_id: 7, identity: { sub: "gg" } },
        idempotent: false,
        acceptedHttpStatuses: [409],
        invoke: (s) => s.bindOAuthAccount("google", 7, { sub: "gg" }),
      },
      {
        rpcName: "BindWechatAccount",
        body: { user_id: 7, identity: { openid: "wx" } },
        idempotent: false,
        acceptedHttpStatuses: [409],
        invoke: (s) => s.bindWechatAccount(7, { openid: "wx" }),
      },
      {
        rpcName: "FindOrCreateWechatUser",
        body: { openid: "wx" },
        idempotent: false,
        invoke: (s) => s.findOrCreateWechatUser({ openid: "wx" }),
      },
      {
        rpcName: "CreateWechatTokenTicket",
        body: { user_id: 7, username: "alice" },
        idempotent: false,
        invoke: (s) => s.createWechatTokenTicket(7, "alice"),
      },
      {
        rpcName: "ExchangeWechatToken",
        body: { ticket: "tk" },
        idempotent: false,
        invoke: (s) => s.exchangeWechatToken("tk"),
      },
      {
        rpcName: "CreateGoogleTokenTicket",
        body: { user_id: 7, username: "alice" },
        idempotent: false,
        invoke: (s) => s.createGoogleTokenTicket(7, "alice"),
      },
      {
        rpcName: "IsAdminUser",
        params: { id: 7 },
        idempotent: true,
        invoke: (s) => s.isAdminUser(7),
      },
      {
        rpcName: "ListOssReferenceUrls",
        idempotent: true,
        invoke: (s) => s.listOssReferenceUrls(),
      },
      {
        rpcName: "CreateGithubTokenTicket",
        body: { user_id: 7, username: "张三 alice" },
        idempotent: false,
        headers: { "X-Username": "alice" },
        invoke: (s) => s.createTokenTicket(7, "张三 alice"),
      },
      {
        rpcName: "GetArticleById",
        params: { id: 3 },
        idempotent: true,
        invoke: (s) => s.getArticleById(3),
      },
      {
        rpcName: "GetArticlesByIds",
        body: { ids: [3, 4] },
        idempotent: true,
        invoke: (s) => s.getArticleByIds([3, 4]),
      },
      {
        rpcName: "GetArticlesByTitle",
        params: { title: "Go" },
        idempotent: true,
        invoke: (s) => s.getArticlesByTitle("Go"),
      },
    ];

    for (const item of grpcCases) {
      it(`验证 ${item.rpcName} 走 gRPC 并透传正确参数与幂等标记`, async () => {
        const callJson = jest
          .fn()
          .mockResolvedValue({ code: 200, msg: "success", data: { ok: 1 } });
        const { service, call } = createService(undefined, {
          isClientEnabled: jest.fn().mockReturnValue(true),
          callJson,
        });

        const result = await item.invoke(service);

        expect(result).toEqual({
          code: 200,
          msg: "success",
          data: { ok: 1 },
        });
        expect(callJson).toHaveBeenCalledTimes(1);
        const firstCall = callJson.mock.calls[0];
        const grpcOptions = firstCall?.[0] as Record<string, unknown>;
        const fallbackFn = firstCall?.[1] as () => Promise<unknown>;
        expect(grpcOptions.serviceName).toBe("spring");
        expect(grpcOptions.rpcName).toBe(item.rpcName);
        expect(grpcOptions.idempotent).toBe(item.idempotent);
        expect(grpcOptions.params).toEqual(item.params);
        expect(grpcOptions.body).toEqual(item.body);
        if (item.acceptedHttpStatuses) {
          expect(grpcOptions.acceptedHttpStatuses).toEqual(
            item.acceptedHttpStatuses,
          );
        }
        if (item.headers) {
          expect(grpcOptions.headers).toEqual(item.headers);
        }
        expect(typeof grpcOptions.httpFallbackPath).toBe("string");
        expect(String(grpcOptions.httpFallbackPath)).toMatch(/^(GET|POST) \//);

        // 验证闭包内保存的 HTTP 兜底分支仍能调用原 Nacos 路径
        await fallbackFn();
        expect(call).toHaveBeenCalledTimes(1);
      });
    }

    it("gRPC 关闭时不调用 gRPC 而直接走 Nacos HTTP", async () => {
      const call = jest.fn().mockResolvedValue({ code: 200, data: 1 });
      const callJson = jest.fn();
      const { service } = createService(call, {
        isClientEnabled: jest.fn().mockReturnValue(false),
        callJson,
      });
      await expect(service.getUserById(1)).resolves.toEqual({
        code: 200,
        data: 1,
      });
      expect(callJson).not.toHaveBeenCalled();
    });
  });
});
