import { WECHAT_TRANSITION } from "./wechat.state";

describe("WECHAT_TRANSITION", () => {
  // 部分 Redis 新版与兼容实现已移除该函数，脚本内调用会直接报错
  it("不调用已移除的 replicate_commands", () => {
    expect(WECHAT_TRANSITION).not.toContain("replicate_commands");
  });

  // 校验脚本仍以读取会话状态开头，避免误删命令
  it("保留 GET 与 PTTL 的读取顺序", () => {
    const body = WECHAT_TRANSITION.trim();
    expect(body.startsWith("local raw = redis.call('GET', KEYS[1])")).toBe(
      true,
    );
    expect(body).toContain("redis.call('PTTL', KEYS[1])");
  });
});
