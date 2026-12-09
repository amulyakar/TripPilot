import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { AuthProvider } from '@/auth/AuthContext';
import { ADMIN, server } from '@/test/server';
import { makeClient } from '@/test/utils';

import { routes } from './router';

// The pages belong to other engineers and hit the API; these tests are about routing.
const page = vi.hoisted(
  () => (text: string) => async () => {
    const React = await import('react');
    return { default: () => React.createElement('h1', null, text) };
  },
);
vi.mock('@/pages/PlanPage', page('Plan page'));
vi.mock('@/pages/TripsPage', page('Trips page'));
vi.mock('@/pages/TripPage', page('Trip page'));
vi.mock('@/pages/AgentsPage', page('How it works page'));
vi.mock('@/pages/AnalyticsPage', page('Insights page'));
vi.mock('@/pages/SettingsPage', page('Settings page'));
vi.mock('@/pages/AdminPage', page('Admin page'));

const signedOut = () =>
  server.use(http.post('/api/auth/refresh', () => HttpResponse.json({ detail: 'No refresh token supplied' }, { status: 401 })));

const asAdmin = () =>
  server.use(
    http.post('/api/auth/refresh', () => HttpResponse.json({ access_token: 't', user: ADMIN })),
    http.get('/api/auth/me', () => HttpResponse.json(ADMIN)),
  );

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={makeClient()}>
      <AuthProvider>
        <RouterProvider router={router} />
      </AuthProvider>
    </QueryClientProvider>,
  );
  return router;
}

describe('router: pages', () => {
  it('renders the Plan page at / inside the app shell', async () => {
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'Plan page' })).toBeInTheDocument();
    expect(screen.getAllByRole('navigation', { name: 'Main' }).length).toBeGreaterThan(0);
    expect(screen.getByRole('main')).toBeInTheDocument();
  });

  it.each([
    ['/trips', 'Trips page'],
    ['/trips/wf1', 'Trip page'],
    ['/how-it-works', 'How it works page'],
    ['/insights', 'Insights page'],
    ['/settings', 'Settings page'],
  ])('renders %s', async (path, heading) => {
    renderAt(path);
    expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
  });
});

describe('router: old addresses redirect', () => {
  it.each([
    ['/history', '/trips', 'Trips page'],
    ['/agents', '/how-it-works', 'How it works page'],
    ['/analytics', '/insights', 'Insights page'],
  ])('%s goes to %s', async (from, to, heading) => {
    const router = renderAt(from);
    expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(to);
  });

  it('sends /workflows/:id to /trips/:id and keeps the query string and hash', async () => {
    const router = renderAt('/workflows/abc123?tab=bookings#top');
    expect(await screen.findByRole('heading', { name: 'Trip page' })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/trips/abc123');
    expect(router.state.location.search).toBe('?tab=bookings');
    expect(router.state.location.hash).toBe('#top');
  });
});

describe('router: signed out', () => {
  it('sends a protected page to /login and remembers where it was headed', async () => {
    signedOut();
    const router = renderAt('/trips');
    // The first load of the real login page is a cold import: allow it a few seconds.
    expect(await screen.findByRole('heading', { name: 'Welcome back' }, { timeout: 8000 })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/login');
    expect((router.state.location.state as { from: { pathname: string } }).from.pathname).toBe('/trips');
    expect(screen.queryByRole('navigation', { name: 'Main' })).toBeNull();
  }, 15000);

  it('shows login and register without the shell', async () => {
    signedOut();
    renderAt('/register');
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeInTheDocument();
  });

  it('shows the not-found page bare (no shell)', async () => {
    signedOut();
    renderAt('/nowhere/at/all');
    expect(await screen.findByRole('heading', { name: /off the map/i })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Main' })).toBeNull();
  });
});

describe('router: not found and admin', () => {
  it('shows the not-found page inside the shell when signed in', async () => {
    renderAt('/nowhere');
    expect(await screen.findByRole('heading', { name: /off the map/i })).toBeInTheDocument();
    expect(screen.getAllByRole('navigation', { name: 'Main' }).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Back to planning' })).toHaveAttribute('href', '/');
  });

  it('sends a non-admin away from /admin', async () => {
    const router = renderAt('/admin');
    expect(await screen.findByRole('heading', { name: 'Plan page' })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/');
    expect(screen.queryByRole('link', { name: 'Admin' })).toBeNull();
  });

  it('lets an admin in and shows the Admin link', async () => {
    asAdmin();
    const router = renderAt('/admin');
    expect(await screen.findByRole('heading', { name: 'Admin page' })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe('/admin');
    await waitFor(() => expect(screen.getAllByRole('link', { name: /Admin/ }).length).toBeGreaterThan(0));
  });
});

describe('router: dev pages', () => {
  it('serves the kitchen sink outside the shell, with no sign-in', async () => {
    signedOut();
    renderAt('/_design');
    expect(await screen.findByRole('heading', { name: 'The boarding pass kit' }, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Main' })).toBeNull();
    // A few primitives from each family rendered without throwing.
    expect(screen.getByRole('button', { name: 'Plan my trip' })).toBeInTheDocument();
    expect(screen.getByRole('tablist', { name: 'Days' })).toBeInTheDocument();
    expect(screen.getByText('Tickets and stamps')).toBeInTheDocument();
  }, 20000);
});
