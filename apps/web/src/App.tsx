import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createBrowserRouter, RouterProvider, type RouteObject } from "react-router";

import { ApiError } from "./api/client";
import { Layout } from "./components/Layout";
import { AgentsPage } from "./pages/AgentsPage";
import { BacktestsPage } from "./pages/BacktestsPage";
import { DatasetsPage } from "./pages/DatasetsPage";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { MissingTokenPage, NotFoundPage, RouteErrorPage } from "./pages/MessagePages";
import { PaperPage } from "./pages/PaperPage";
import { PapersPage } from "./pages/PapersPage";
import { ProjectPage } from "./pages/ProjectPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SpecificationPage } from "./pages/SpecificationPage";
import { SpecificationsPage } from "./pages/SpecificationsPage";
import { StrategiesPage } from "./pages/StrategiesPage";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    errorElement: (
      <Layout>
        <RouteErrorPage />
      </Layout>
    ),
    children: [
      { index: true, element: <ProjectsPage /> },
      { path: "projects/:projectId", element: <ProjectPage /> },
      { path: "projects/:projectId/agents", element: <AgentsPage /> },
      { path: "projects/:projectId/backtests", element: <BacktestsPage /> },
      { path: "projects/:projectId/experiments", element: <ExperimentsPage /> },
      { path: "projects/:projectId/datasets", element: <DatasetsPage /> },
      { path: "projects/:projectId/papers", element: <PapersPage /> },
      { path: "projects/:projectId/papers/:paperId", element: <PaperPage /> },
      { path: "projects/:projectId/specifications", element: <SpecificationsPage /> },
      { path: "projects/:projectId/strategies", element: <StrategiesPage /> },
      {
        path: "projects/:projectId/specifications/:specId",
        element: <SpecificationPage />,
      },
      { path: "settings", element: <SettingsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (count, error) =>
          count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
        refetchOnWindowFocus: false,
      },
    },
  });
}

export function App({ token }: { token: string | null }) {
  const [queryClient] = useState(createQueryClient);
  const [router] = useState(() => createBrowserRouter(routes));
  if (!token) return <MissingTokenPage />;
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
