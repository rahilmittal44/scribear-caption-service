const LOCALE = "en-US";
const CLOCK = new Intl.DateTimeFormat(LOCALE, { hour: "numeric", minute: "2-digit" });
const DATE_TIME = new Intl.DateTimeFormat(LOCALE, {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

/** "10:46 AM" */
export function formatClock(date: Date): string {
  return CLOCK.format(date);
}

/** "Nov 18, 2:40 PM" */
export function formatDateTime(iso: string): string {
  return DATE_TIME.format(new Date(iso));
}

/** "https://www.youtube.com/watch?v=x" → "youtube.com/watch?v=x" */
export function displayUrl(url: string): string {
  return url.replace(/^https?:\/\/(www\.)?/, "");
}
