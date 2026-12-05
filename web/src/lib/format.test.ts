import { displayUrl, formatClock, formatDateTime } from "./format";

const NOW = new Date(2026, 11, 3, 10, 46);
const at = (...parts: [number, number, number, number, number]) => new Date(...parts).toISOString();

describe("formatClock", () => {
  it("uses a 12-hour clock", () => {
    expect(formatClock(NOW)).toBe("10:46 AM");
    expect(formatClock(new Date(2026, 11, 3, 16, 5))).toBe("4:05 PM");
  });
});

describe("formatDateTime", () => {
  it("gives the month, day and time", () => {
    expect(formatDateTime(at(2026, 10, 18, 14, 40))).toBe("Nov 18, 2:40 PM");
  });
});

describe("displayUrl", () => {
  it("drops the scheme and www", () => {
    expect(displayUrl("https://www.youtube.com/watch?v=abc")).toBe("youtube.com/watch?v=abc");
    expect(displayUrl("http://youtu.be/abc")).toBe("youtu.be/abc");
  });
});
