import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  Outlet,
  RouterProvider,
  ScrollRestoration,
  useLocation,
  useParams,
  type DataRouter,
  type RouteObject,
} from "react-router";

import { Header } from "./components/Header";
import { Unavailable } from "./components/Unavailable";
import { createQueryClient } from "./lib/queries";
import { useTheme } from "./lib/theme";
import { Home } from "./pages/Home";
import { Track } from "./pages/Track";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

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

function TrackRoute() {
  const { jobId = "" } = useParams();
  const { hash } = useLocation();
  // A malformed ID can never match a job, so the page skips the request.
  const validId = UUID.test(jobId) ? jobId.toLowerCase() : null;
  // The key restarts the page for another job, or when a link with a
  // different token is pasted over the address of the same job.
  return <Track key={`${validId}${hash}`} jobId={validId} />;
}

function Layout() {
  const { theme, toggleTheme } = useTheme();
  const { pathname, hash } = useLocation();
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
      <Outlet />
      <ScrollRestoration />
    </>
  );
}

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      { path: "jobs/:jobId", element: <TrackRoute /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];

export function App({ router }: { router: DataRouter }) {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
