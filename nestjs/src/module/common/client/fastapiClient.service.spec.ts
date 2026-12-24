import type { NacosService } from "src/module/common/nacos";
import type { GrpcClientService } from "src/module/common/grpc";
import { FastapiClientService } from "./fastapiClient.service";

describe("FastapiClientService", () => {
  it("gRPC 关闭时调用原 GET /analyze/internal/wordcloud-url 并原样返回响应", async () => {
    const httpResponse = {
      code: 200,
      msg: "success",
      data: "https://oss/w.png",
    };
    const nacosCall = jest.fn().mockResolvedValue(httpResponse);
    const callJson = jest.fn();
    const service = new FastapiClientService(
      { call: nacosCall } as unknown as NacosService,
      {
        isClientEnabled: jest.fn().mockReturnValue(false),
        callJson,
      } as unknown as GrpcClientService,
    );

    await expect(service.getWordcloudUrl()).resolves.toEqual(httpResponse);
    expect(nacosCall).toHaveBeenCalledWith({
      serviceName: "fastapi",
      method: "GET",
      path: "/analyze/internal/wordcloud-url",
    });
    expect(callJson).not.toHaveBeenCalled();
  });

  it("gRPC 开启时走 GetWordcloudUrl RPC 并保留只读回退 HTTP 分支", async () => {
    const httpResponse = { code: 200, msg: "success", data: null };
    const nacosCall = jest.fn().mockResolvedValue(httpResponse);
    const callJson = jest
      .fn()
      .mockImplementation(
        async (
          _options: Record<string, unknown>,
          fallback: () => Promise<Record<string, unknown>>,
        ) => fallback(),
      );
    const service = new FastapiClientService(
      { call: nacosCall } as unknown as NacosService,
      {
        isClientEnabled: jest.fn().mockReturnValue(true),
        callJson,
      } as unknown as GrpcClientService,
    );

    await expect(service.getWordcloudUrl()).resolves.toEqual(httpResponse);
    const [options, fallbackFn] = callJson.mock.calls[0]!;
    expect(options).toEqual(
      expect.objectContaining({
        serviceName: "fastapi",
        serviceFullName: "fastapi.analyze.AnalyzeInternalService",
        rpcName: "GetWordcloudUrl",
        idempotent: true,
        httpFallbackPath: "GET /analyze/internal/wordcloud-url",
      }),
    );
    expect(typeof fallbackFn).toBe("function");
    expect(nacosCall).toHaveBeenCalledWith({
      serviceName: "fastapi",
      method: "GET",
      path: "/analyze/internal/wordcloud-url",
    });
  });
});
