import type { ReactNode } from "react";

// Stroke icons from the design handoff (Icon.dc.html), drawn on a 24px grid.
const DEFAULT_STROKE = 2;
const LIGHT_STROKE = 1.75;
const SPINNER_STROKE = 2.5;

const ICONS = {
  clock: { body: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></> },
  process: { body: <><path d="M20 12a8 8 0 1 1-2.34-5.66" /><path d="M20 4v4h-4" /></> },
  check: { body: <><circle cx="12" cy="12" r="9" /><path d="M8 12.5l2.7 2.7L16 9.8" /></> },
  x: { body: <><circle cx="12" cy="12" r="9" /><path d="M9 9l6 6M15 9l-6 6" /></> },
  alert: {
    body: <><path d="M12 3.5 2.5 20h19L12 3.5z" /><path d="M12 10v4" /><path d="M12 17.2v.1" /></>,
  },
  info: {
    body: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5" /><path d="M12 7.8v.1" /></>,
  },
  link: {
    body: (
      <>
        <path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1" />
        <path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1" />
      </>
    ),
  },
  copy: {
    body: <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a2 2 0 0 1 2-2h8" /></>,
  },
  download: {
    body: <><path d="M12 4v11" /><path d="M7 10l5 5 5-5" /><path d="M5 20h14" /></>,
  },
  wifioff: {
    body: (
      <>
        <path d="M3 3l18 18" />
        <path d="M8.5 16.5a5 5 0 0 1 7 0" />
        <path d="M5 12.9a10 10 0 0 1 5.2-2.7" />
        <path d="M19 12.9a10 10 0 0 0-2.4-1.6" />
        <path d="M2 8.8a15 15 0 0 1 4.2-2.7" />
        <path d="M22 8.8A15 15 0 0 0 10.7 5" />
        <path d="M12 20h.01" />
      </>
    ),
  },
  arrowleft: { body: <><path d="M19 12H5" /><path d="M11 6l-6 6 6 6" /></> },
  external: {
    body: (
      <>
        <path d="M14 4h6v6" />
        <path d="M20 4l-9 9" />
        <path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
      </>
    ),
  },
  moon: { body: <path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" /> },
  sun: {
    body: (
      <>
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
      </>
    ),
  },
  spinner: {
    stroke: SPINNER_STROKE,
    body: <><circle cx="12" cy="12" r="9" opacity="0.3" /><path d="M12 3a9 9 0 0 1 9 9" /></>,
  },
  inbox: {
    stroke: LIGHT_STROKE,
    body: (
      <>
        <path d="M3 13l3-8h12l3 8" />
        <path d="M3 13v6h18v-6" />
        <path d="M3 13h5l1.5 2.5h5L16 13h5" />
      </>
    ),
  },
  linkoff: {
    stroke: LIGHT_STROKE,
    body: (
      <>
        <path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1" />
        <path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1" />
        <path d="M3 3l18 18" />
      </>
    ),
  },
  hourglass: {
    stroke: LIGHT_STROKE,
    body: (
      <>
        <path d="M6 3h12M6 21h12" />
        <path d="M7 3v3a5 5 0 0 0 10 0V3" />
        <path d="M7 21v-3a5 5 0 0 1 10 0v3" />
      </>
    ),
  },
} satisfies Record<string, { body: ReactNode; stroke?: number }>;

export type IconName = keyof typeof ICONS;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  const icon: { body: ReactNode; stroke?: number } = ICONS[name];
  return (
    <svg
      className={name === "spinner" ? "icon icon-spinner" : "icon"}
      data-icon={name}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={icon.stroke ?? DEFAULT_STROKE}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {icon.body}
    </svg>
  );
}
