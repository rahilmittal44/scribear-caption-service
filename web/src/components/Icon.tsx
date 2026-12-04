import {
  ArrowLeft,
  CircleCheck,
  CircleX,
  Clock,
  Copy,
  Download,
  ExternalLink,
  Hourglass,
  Inbox,
  Info,
  Link,
  Link2Off,
  LoaderCircle,
  Moon,
  RotateCw,
  Sun,
  TriangleAlert,
  WifiOff,
  type LucideIcon,
} from "lucide-react";

const ICONS = {
  clock: Clock,
  process: RotateCw,
  check: CircleCheck,
  x: CircleX,
  alert: TriangleAlert,
  info: Info,
  link: Link,
  copy: Copy,
  download: Download,
  wifioff: WifiOff,
  arrowleft: ArrowLeft,
  external: ExternalLink,
  moon: Moon,
  sun: Sun,
  spinner: LoaderCircle,
  inbox: Inbox,
  linkoff: Link2Off,
  hourglass: Hourglass,
} satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof ICONS;

const DEFAULT_SIZE_PX = 20;
// The large empty-state icons use a thinner line, as in the design mockups.
const LIGHT_STROKE = 1.75;
const LIGHT_ICONS = new Set<IconName>(["inbox", "linkoff", "hourglass"]);

export function Icon({ name, size = DEFAULT_SIZE_PX }: { name: IconName; size?: number }) {
  const Component = ICONS[name];
  return (
    <Component
      className={name === "spinner" ? "icon icon-spinner" : "icon"}
      data-icon={name}
      size={size}
      strokeWidth={LIGHT_ICONS.has(name) ? LIGHT_STROKE : undefined}
      aria-hidden="true"
    />
  );
}
