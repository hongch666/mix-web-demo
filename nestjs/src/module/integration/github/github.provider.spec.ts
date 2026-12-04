import { GithubOAuthProvider } from "./github.provider";

describe("GithubOAuthProvider", () => {
  it("缺少 OAuth 配置时校验失败", () => {
    const provider = new GithubOAuthProvider(
      { get: () => ({ oauth: {} }) } as never,
      {} as never,
    );
    expect(() => provider.validateConfig()).toThrow();
  });
});
