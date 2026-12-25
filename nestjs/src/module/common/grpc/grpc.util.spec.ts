import { toBooleanFlag, toQueryString } from "./grpc.util";

describe("grpc.util 工具函数", () => {
  it("toBooleanFlag 支持布尔、1/yes/on/true 与 0/no/off/false 解析", () => {
    expect(toBooleanFlag(true, false)).toBe(true);
    expect(toBooleanFlag(false, true)).toBe(false);
    for (const truthy of ["true", "TRUE", " 1 ", "yes", "on"]) {
      expect(toBooleanFlag(truthy, false)).toBe(true);
    }
    for (const falsy of ["false", "False", "0", "no", "off"]) {
      expect(toBooleanFlag(falsy, true)).toBe(false);
    }
  });

  it("toBooleanFlag 对 undefined、null、数字与未识别字符串返回默认值", () => {
    expect(toBooleanFlag(undefined, true)).toBe(true);
    expect(toBooleanFlag(undefined, false)).toBe(false);
    expect(toBooleanFlag(null, true)).toBe(true);
    expect(toBooleanFlag(123, false)).toBe(false);
    expect(toBooleanFlag("maybe", true)).toBe(true);
  });

  it("toQueryString 仅接受字符串、有限数字与布尔值", () => {
    expect(toQueryString("abc")).toBe("abc");
    expect(toQueryString(42)).toBe("42");
    expect(toQueryString(true)).toBe("true");
    expect(toQueryString(false)).toBe("false");
    expect(toQueryString(Number.NaN)).toBe("");
    expect(toQueryString(Number.POSITIVE_INFINITY)).toBe("");
    expect(toQueryString(null)).toBe("");
    expect(toQueryString(undefined)).toBe("");
    expect(toQueryString({ a: 1 })).toBe("");
  });
});
