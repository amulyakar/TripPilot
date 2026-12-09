import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';

import { useAuth } from '@/auth/AuthContext';
import { LogoMark } from '@/ui/brand/Logo';

/** Full-screen placeholder while the silent session refresh runs. */
export function Splash() {
  return (
    <div role="status" aria-live="polite" className="grid min-h-screen place-items-center bg-bg">
      <div className="flex flex-col items-center gap-4">
        <LogoMark size={44} aria-hidden className="animate-pulse-soft" />
        <span className="sr-only">Loading TripPilot</span>
      </div>
    </div>
  );
}

/**
 * A layout route: renders its children only for a signed-in user. Others go to /login
 * and come back to where they were headed (`location.state.from`).
 */
export function ProtectedRoute({ children }: { children?: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Splash />;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  return <>{children ?? <Outlet />}</>;
}

/** Admin only. Anyone else is sent home rather than shown a dead end. */
export function AdminRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  if (user?.role !== 'admin') return <Navigate to="/" replace />;
  return <>{children}</>;
}
