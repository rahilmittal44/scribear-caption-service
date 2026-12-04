import { displayUrl, formatClock, formatRetry, formatSubmitted } from "./format";

const NOW = new Date(2026, 11, 3, 10, 46);
const at = (...parts: [number, number, number, number, number]) => new Date(...parts).toISOString();

describe("formatClock", () => {
  it("uses a 12-hour clock", () => {
    expect(formatClock(NOW)).toBe("10:46 AM");
    expect(formatClock(new Date(2026, 11, 3, 16, 5))).toBe("4:05 PM");
  });
});

describe("formatSubmitted", () => {
  it.each([
    [at(2026, 11, 3, 10, 46), "just now"],
    [at(2026, 11, 3, 10, 47), "just now"],
    [at(2026, 11, 3, 10, 40), "6 min ago"],
    [at(2026, 11, 3, 9, 47), "59 min ago"],
    [at(2026, 11, 3, 9, 12), "today, 9:12 AM"],
    [at(2026, 11, 2, 16, 15), "yesterday, 4:15 PM"],
    [at(2026, 10, 18, 14, 40), "Nov 18, 2:40 PM"],
  ])("formats %s as %s", (iso, expected) => {
    expect(formatSubmitted(iso, NOW)).toBe(expected);
  });

  it("treats an hour-old job from before midnight as yesterday", () => {
    const justAfterMidnight = new Date(2026, 11, 3, 0, 30);
    expect(formatSubmitted(at(2026, 11, 2, 23, 15), justAfterMidnight)).toBe(
      "yesterday, 11:15 PM",
    );
  });

  it("returns nothing for an unreadable date", () => {
    expect(formatSubmitted("not a date", NOW)).toBe("");
  });
});

describe("displayUrl", () => {
  it("drops the scheme and www", () => {
    expect(displayUrl("https://www.youtube.com/watch?v=abc")).toBe("youtube.com/watch?v=abc");
    expect(displayUrl("http://youtu.be/abc")).toBe("youtu.be/abc");
  });
});

describe("formatRetry", () => {
  it("gives the clock time and rounds minutes up", () => {
    expect(formatRetry(18 * 60 + 1, NOW)).toEqual({ time: "11:04 AM", minutes: 19 });
  });

  it("never says zero minutes", () => {
    expect(formatRetry(0, NOW)).toEqual({ time: "10:46 AM", minutes: 1 });
  });
});
