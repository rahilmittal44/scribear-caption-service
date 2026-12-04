import { useEffect, useRef } from "react";

import { Header } from "./components/Header";
import { Unavailable } from "./components/Unavailable";
import { matchRoute, useHash, usePathname } from "./lib/router";
import { useTheme } from "./lib/theme";
import { Home } from "./pages/Home";
import { Track } from "./pages/Track";

function NotFound() {
  useEffect(() => {
    document.title = "Page not found · ScribeAR Captions";
  }, []);
  return (
    <main className="page page-track" tabIndex={-1}>
      <Unavailable icon="linkoff" title="Page not found">
        This address doesn’t match a page on this site. Check the link, or start from the home page.
      </Unavailable>
    </main>
  );
}

function Page({ pathname, hash }: { pathname: string; hash: string }) {
  const route = matchRoute(pathname);
  switch (route.page) {
    case "home":
      return <Home />;
    case "track":
      // The key restarts the page for another job, or when a link with a
      // different token is pasted over the address of the same job.
      return <Track key={`${route.jobId}${hash}`} jobId={route.jobId} />;
    case "notfound":
      return <NotFound />;
  }
}

export function App() {
  const { theme, toggleTheme } = useTheme();
  const pathname = usePathname();
  const hash = useHash();
  const firstPage = useRef(true);

  // A page swap without a reload leaves focus on a link that no longer exists.
  // Move it to the new page so keyboard and screen-reader users start there.
  // A new fragment restarts the tracking page, so it counts as a swap too.
  useEffect(() => {
    if (firstPage.current) {
      firstPage.current = false;
      return;
    }
    document.querySelector<HTMLElement>("main")?.focus();
  }, [pathname, hash]);

  return (
    <>
      <Header theme={theme} onToggleTheme={toggleTheme} />
      <Page pathname={pathname} hash={hash} />
    </>
  );
}
