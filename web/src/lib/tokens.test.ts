import { tokenFromHash } from "./tokens";

describe("tracking tokens", () => {
  it("reads the token from a tracking link fragment", () => {
    expect(tokenFromHash("#token=abc:def")).toBe("abc:def");
    expect(tokenFromHash("#token=abc:def&utm=1")).toBe("abc:def");
    // Some mail clients percent-encode the link or add their own parameters first.
    expect(tokenFromHash("#token=abc%3Adef")).toBe("abc:def");
    expect(tokenFromHash("#utm=1&token=abc:def")).toBe("abc:def");
    expect(tokenFromHash("#token=&utm=1")).toBeNull();
    expect(tokenFromHash("#token=")).toBeNull();
    expect(tokenFromHash("#other=abc")).toBeNull();
    expect(tokenFromHash("")).toBeNull();
  });
});
