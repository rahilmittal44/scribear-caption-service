import { getToken, saveToken, tokenFromHash, trackingPath } from "./tokens";

describe("tracking tokens", () => {
  it("saves tokens per job", () => {
    saveToken("a", "token-a");
    saveToken("b", "token-b");
    expect(getToken("a")).toBe("token-a");
    expect(getToken("b")).toBe("token-b");
    expect(getToken("c")).toBeNull();
  });

  it.each(["not json", "[1]", "null", '"text"'])("ignores corrupt storage %s", (stored) => {
    localStorage.setItem("scribear.trackingTokens", stored);
    expect(getToken("a")).toBeNull();
    saveToken("a", "token-a");
    expect(getToken("a")).toBe("token-a");
  });

  it("ignores a stored value that is not a string", () => {
    localStorage.setItem("scribear.trackingTokens", JSON.stringify({ a: 5, b: "" }));
    expect(getToken("a")).toBeNull();
    expect(getToken("b")).toBeNull();
  });

  it("keeps working when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => {
      saveToken("a", "token-a");
    }).not.toThrow();
    expect(getToken("a")).toBeNull();
  });

  it("reads the token from a tracking link fragment", () => {
    expect(tokenFromHash("#token=abc:def")).toBe("abc:def");
    expect(tokenFromHash("#token=abc:def&utm=1")).toBe("abc:def");
    expect(tokenFromHash("#token=&utm=1")).toBeNull();
    expect(tokenFromHash("#token=")).toBeNull();
    expect(tokenFromHash("#other=abc")).toBeNull();
    expect(tokenFromHash("")).toBeNull();
  });

  it("builds a tracking path with or without a token", () => {
    expect(trackingPath("id", "abc")).toBe("/jobs/id#token=abc");
    expect(trackingPath("id", null)).toBe("/jobs/id");
  });
});
