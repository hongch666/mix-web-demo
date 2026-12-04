jest.mock("uuid", () => ({ v4: () => "unit-test-lock" }));
import type { GithubOAuthProvider } from "./github.provider";
import { GithubService } from "./github.service";

describe("GithubService", () => {
  // 验证平台配置缺失时拒绝生成授权地址
  it("平台配置校验失败时拒绝生成授权地址", async () => {
    const provider = {
      name: "github",
      validateConfig: jest.fn(() => {
        throw new Error("missing config");
      }),
    } as unknown as GithubOAuthProvider;
    const service = new GithubService(
      { getClient: jest.fn() } as never,
      { error: jest.fn() } as never,
      provider,
    );
    await expect(
      service.buildAuthorizeUrl({ redirect: "/home" }),
    ).rejects.toThrow();
  });
});
