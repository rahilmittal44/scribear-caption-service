import { useSyncExternalStore, type AnchorHTMLAttributes, type MouseEvent } from "react";

const NAVIGATE_EVENT = "scribear:navigate";
const JOB_PATH = /^\/jobs\/([^/]+)\/?$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type Route =
  | { page: "home" }
  | { page: "track"; jobId: string | null }
  | { page: "notfound" };

export function matchRoute(pathname: string): Route {
  if (pathname === "/" || pathname === "/index.html") return { page: "home" };
  const job = JOB_PATH.exec(pathname);
  if (job?.[1]) {
    // A malformed ID can never match a job, so skip the request.
    return { page: "track", jobId: UUID.test(job[1]) ? job[1].toLowerCase() : null };
  }
  return { page: "notfound" };
}

export function navigate(to: string): void {
  window.history.pushState(null, "", to);
  window.dispatchEvent(new Event(NAVIGATE_EVENT));
  window.scrollTo?.(0, 0);
}

function subscribe(onChange: () => void): () => void {
  const events = ["popstate", "hashchange", NAVIGATE_EVENT];
  for (const name of events) window.addEventListener(name, onChange);
  return () => {
    for (const name of events) window.removeEventListener(name, onChange);
  };
}

export function usePathname(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}

/** The fragment, such as `#token=abc`. It changes when a tracking link is pasted over the address. */
export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}

/** A same-site link that swaps the page without a full reload. */
export function Link({
  to,
  onClick,
  ...rest
}: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    const plainLeftClick =
      event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
    if (event.defaultPrevented || !plainLeftClick) return;
    event.preventDefault();
    navigate(to);
  };
  return <a {...rest} href={to} onClick={handleClick} />;
}
