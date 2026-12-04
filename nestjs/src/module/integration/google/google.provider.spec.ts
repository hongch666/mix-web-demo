import { GoogleOAuthProvider } from "./google.provider";

describe("GoogleOAuthProvider", () => {
  it("缺少 OAuth 配置时校验失败", () => {
    const provider = new GoogleOAuthProvider(
      { get: () => ({ oauth: {} }) } as never,
      {} as never,
    );
    expect(() => provider.validateConfig()).toThrow();
  });
});
