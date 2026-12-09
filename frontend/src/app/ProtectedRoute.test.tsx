import { screen } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { Route, Routes, useLocation } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { ADMIN, server } from '@/test/server';
import { renderApp } from '@/test/utils';

import { AdminRoute, ProtectedRoute } from './ProtectedRoute';

function LoginProbe() {
  const location = useLocation();
  const from = (location.state as { from?: { pathname: string; search: string } } | null)?.from;
  return <p>Login screen, came from {from ? `${from.pathname}${from.search}` : 'nowhere'}</p>;
}

const tree = (
  <Routes>
    <Route path="/login" element={<LoginProbe />} />
    <Route element={<ProtectedRoute />}>
      <Route path="/secret" element={<p>The secret page</p>} />
      <Route
        path="/admin"
        element={
          <AdminRoute>
            <p>Admin only</p>
          </AdminRoute>
        }
      />
    </Route>
    <Route path="/" element={<p>Home</p>} />
  </Routes>
);

const signedOut = () =>
  server.use(http.post('/api/auth/refresh', () => HttpResponse.json({ detail: 'none' }, { status: 401 })));

describe('ProtectedRoute', () => {
  it('shows a loading status while the session is being restored', async () => {
    renderApp(tree, { route: '/secret' });
    expect(screen.getByRole('status')).toHaveTextContent('Loading TripPilot');
    expect(await screen.findByText('The secret page')).toBeInTheDocument();
  });

  it('renders the page for a signed-in user', async () => {
    renderApp(tree, { route: '/secret' });
    expect(await screen.findByText('The secret page')).toBeInTheDocument();
  });

  it('redirects a signed-out visitor to /login and remembers the page and its query', async () => {
    signedOut();
    renderApp(tree, { route: '/secret?x=1' });
    expect(await screen.findByText('Login screen, came from /secret?x=1')).toBeInTheDocument();
    expect(screen.queryByText('The secret page')).toBeNull();
  });
});

describe('AdminRoute', () => {
  it('sends a regular user home', async () => {
    renderApp(tree, { route: '/admin' });
    expect(await screen.findByText('Home')).toBeInTheDocument();
    expect(screen.queryByText('Admin only')).toBeNull();
  });

  it('admits an admin', async () => {
    server.use(
      http.post('/api/auth/refresh', () => HttpResponse.json({ access_token: 't', user: ADMIN })),
      http.get('/api/auth/me', () => HttpResponse.json(ADMIN)),
    );
    renderApp(tree, { route: '/admin' });
    expect(await screen.findByText('Admin only')).toBeInTheDocument();
  });
});
