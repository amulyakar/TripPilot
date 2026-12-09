import { lazy, Suspense, type ReactNode } from 'react';
import {
  createBrowserRouter,
  Navigate,
  Outlet,
  ScrollRestoration,
  useLocation,
  useParams,
  type RouteObject,
} from 'react-router-dom';

import { useAuth } from '@/auth/AuthContext';
import { Skeleton } from '@/ui/Misc';

import { AppShell } from './AppShell';
import { RouteError } from './ErrorBoundary';
import { PageContainer } from './PageHeader';
import { AdminRoute, ProtectedRoute, Splash } from './ProtectedRoute';

// Every page is lazy: the first paint only carries the shell.
const LoginPage = lazy(() => import('@/pages/LoginPage'));
const RegisterPage = lazy(() => import('@/pages/RegisterPage'));
const NotFoundPage = lazy(() => import('@/pages/NotFoundPage'));
const PlanPage = lazy(() => import('@/pages/PlanPage'));
const TripPage = lazy(() => import('@/pages/TripPage'));
const TripsPage = lazy(() => import('@/pages/TripsPage'));
const AgentsPage = lazy(() => import('@/pages/AgentsPage'));
const AnalyticsPage = lazy(() => import('@/pages/AnalyticsPage'));
const SettingsPage = lazy(() => import('@/pages/SettingsPage'));
const AdminPage = lazy(() => import('@/pages/AdminPage'));

/** The shape of a page while its code loads: a title block and a few cards. */
export function PageSkeleton() {
  return (
    <PageContainer>
      <div role="status" className="sr-only">
        Loading
      </div>
      <Skeleton className="mb-3 h-3 w-24" />
      <Skeleton className="mb-4 h-10 w-2/3 max-w-md" />
      <Skeleton className="mb-8 h-4 w-1/2 max-w-sm" />
      <div className="grid gap-4 md:grid-cols-3">
        <Skeleton className="h-40 rounded-lg" />
        <Skeleton className="h-40 rounded-lg" />
        <Skeleton className="h-40 rounded-lg" />
      </div>
    </PageContainer>
  );
}

function Lazy({ children }: { children: ReactNode }) {
  return <Suspense fallback={<PageSkeleton />}>{children}</Suspense>;
}

const page = (element: ReactNode) => <Lazy>{element}</Lazy>;

/** `/workflows/:id` becomes `/trips/:id`, keeping the query string and hash. */
function RedirectToTrip() {
  const { id } = useParams();
  const { search, hash } = useLocation();
  return <Navigate to={`/trips/${id ?? ''}${search}${hash}`} replace />;
}

/** The catch-all: inside the shell when signed in, bare when not. */
function MaybeShell() {
  const { user, loading } = useAuth();
  if (loading) return <Splash />;
  return user ? <AppShell /> : <Outlet />;
}

/** Layout for routes outside the shell (login, register, dev pages). */
function BareLayout() {
  return (
    <>
      <Outlet />
      <ScrollRestoration />
    </>
  );
}

const devRoutes: RouteObject[] = import.meta.env.DEV
  ? [
      // Public and outside the shell, but still inside the providers and the theme.
      { path: '_design', lazy: async () => ({ Component: (await import('./dev/DesignPage')).default }) },
      {
        path: '_dev/results',
        lazy: async () => ({ Component: (await import('@/features/trip/results/DevPreview')).default }),
      },
      {
        path: '_dev/live',
        lazy: async () => ({ Component: (await import('@/features/trip/live/DevPreview')).default }),
      },
    ]
  : [];

export const routes: RouteObject[] = [
  {
    errorElement: <RouteError />,
    children: [
      {
        element: <BareLayout />,
        children: [
          { path: 'login', element: page(<LoginPage />) },
          { path: 'register', element: page(<RegisterPage />) },
          ...devRoutes,
        ],
      },
      {
        element: <ProtectedRoute />,
        children: [
          {
            element: <AppShell />,
            children: [
              {
                // An error inside a page keeps the shell on screen.
                errorElement: <RouteError />,
                children: [
                  { index: true, element: page(<PlanPage />) },
                  { path: 'trips', element: page(<TripsPage />) },
                  { path: 'trips/:id', element: page(<TripPage />) },
                  { path: 'how-it-works', element: page(<AgentsPage />) },
                  { path: 'insights', element: page(<AnalyticsPage />) },
                  { path: 'settings', element: page(<SettingsPage />) },
                  {
                    path: 'admin',
                    element: (
                      <AdminRoute>
                        <Lazy>
                          <AdminPage />
                        </Lazy>
                      </AdminRoute>
                    ),
                  },
                  // Old addresses keep working.
                  { path: 'workflows/:id', element: <RedirectToTrip /> },
                  { path: 'history', element: <Navigate to="/trips" replace /> },
                  { path: 'agents', element: <Navigate to="/how-it-works" replace /> },
                  { path: 'analytics', element: <Navigate to="/insights" replace /> },
                ],
              },
            ],
          },
        ],
      },
      {
        element: <MaybeShell />,
        children: [{ path: '*', element: page(<NotFoundPage />) }],
      },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}
