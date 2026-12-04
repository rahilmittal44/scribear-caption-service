const LOCALE = "en-US";
const MS_PER_SECOND = 1_000;
const SECONDS_PER_MINUTE = 60;
const MS_PER_MINUTE = MS_PER_SECOND * SECONDS_PER_MINUTE;
const MINUTES_PER_HOUR = 60;

const CLOCK: Intl.DateTimeFormatOptions = { hour: "numeric", minute: "2-digit" };
const MONTH_DAY: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };

/** "10:46 AM" */
export function formatClock(date: Date): string {
  return date.toLocaleTimeString(LOCALE, CLOCK);
}

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

/** "just now", "6 min ago", "today, 9:12 AM", "yesterday, 4:15 PM" or "Nov 18, 2:40 PM". */
export function formatSubmitted(iso: string, now: Date): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const minutes = Math.floor((now.getTime() - date.getTime()) / MS_PER_MINUTE);
  if (minutes < 1) return "just now";
  if (minutes < MINUTES_PER_HOUR) return `${minutes} min ago`;

  const clock = formatClock(date);
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (startOfDay(date) === startOfDay(now)) return `today, ${clock}`;
  if (startOfDay(date) === yesterday.getTime()) return `yesterday, ${clock}`;
  return `${date.toLocaleDateString(LOCALE, MONTH_DAY)}, ${clock}`;
}

/** "https://www.youtube.com/watch?v=x" → "youtube.com/watch?v=x" */
export function displayUrl(url: string): string {
  return url.replace(/^https?:\/\/(www\.)?/, "");
}

/** When a Retry-After delay ends, as a clock time and whole minutes from now. */
export function formatRetry(seconds: number, now: Date): { time: string; minutes: number } {
  return {
    time: formatClock(new Date(now.getTime() + seconds * MS_PER_SECOND)),
    minutes: Math.max(1, Math.ceil(seconds / SECONDS_PER_MINUTE)),
  };
}
