import { tokenFromHash } from "./tokens";

describe("tracking tokens", () => {
  it("reads the token from a tracking link fragment", () => {
    expect(tokenFromHash("#token=abc:def")).toBe("abc:def");
    expect(tokenFromHash("#token=abc:def&utm=1")).toBe("abc:def");
    expect(tokenFromHash("#token=&utm=1")).toBeNull();
    expect(tokenFromHash("#token=")).toBeNull();
    expect(tokenFromHash("#other=abc")).toBeNull();
    expect(tokenFromHash("")).toBeNull();
  });
});
