import { WECHAT_TRANSITION } from "./wechat.state";

describe("WECHAT_TRANSITION", () => {
  // 部分 Redis 新版与兼容实现已移除该函数，脚本内调用会直接报错
  it("不调用已移除的 replicate_commands", () => {
    expect(WECHAT_TRANSITION).not.toContain("replicate_commands");
  });

  // TIME 属非确定性命令，其后的写命令会被服务端拒绝
  it("不调用非确定性命令 TIME", () => {
    expect(WECHAT_TRANSITION).not.toContain("TIME");
  });

  // 校验脚本仍以读取会话状态开头，避免误删命令
  it("保留 GET 与 PTTL 的读取顺序", () => {
    const body = WECHAT_TRANSITION.trim();
    expect(body.startsWith("local raw = redis.call('GET', KEYS[1])")).toBe(
      true,
    );
    expect(body).toContain("redis.call('PTTL', KEYS[1])");
  });

  // 当前时间由调用方通过 ARGV[5] 传入
  it("从 ARGV[5] 读取当前时间", () => {
    expect(WECHAT_TRANSITION).toContain("local now = tonumber(ARGV[5]) or 0");
  });
});
