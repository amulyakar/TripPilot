/**
 * Session handling, and the cache boundary between sessions.
 *
 * The QueryClient is a module singleton, so without an explicit clear the
 * incoming user's first render is served the previous user's cached dashboard,
 * history and analytics. The backend isolation is correct; this is purely the
 * client, and switching between the demo user and the admin is an ordinary
 * thing to do during a demo.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';

import { getAccessToken, setAccessToken } from '../api/client';
import { ADMIN, USER, server } from '../test/server';
import { AuthProvider, useAuth } from './AuthContext';

function harness(client: QueryClient) {
  function Probe() {
    const { user, loading, login, logout } = useAuth();
    return (
      <div>
        <span data-testid="state">
          {loading ? 'loading' : (user?.email ?? 'signed-out')}
        </span>
        <button onClick={() => login('demo@trippilot.app', 'pw')}>sign in</button>
        <button onClick={() => logout()}>sign out</button>
      </div>
    );
  }

  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }

  return render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
    { wrapper: Wrapper },
  );
}

function seededClient() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: 0 } } });
  client.setQueryData(['workflows', 25, 0, 'all'], {
    items: [{ workflow_id: 'secret', user_request: 'the previous user’s request' }],
    total: 1,
  });
  client.setQueryData(['analytics'], { total_workflows: 99 });
  return client;
}

describe('AuthProvider', () => {
  it('restores a session from the refresh cookie on mount', async () => {
    setAccessToken(null);
    harness(new QueryClient());
    expect(await screen.findByText('demo@agentflow.local')).toBeInTheDocument();
  });

  it('stays signed out when there is no refresh cookie', async () => {
    server.use(http.post('/api/auth/refresh', () => new HttpResponse(null, { status: 401 })));
    harness(new QueryClient());
    expect(await screen.findByText('signed-out')).toBeInTheDocument();
  });

  it('clears cached queries on sign in, so one user never sees another’s data', async () => {
    server.use(http.post('/api/auth/refresh', () => new HttpResponse(null, { status: 401 })));
    const client = seededClient();
    harness(client);
    await screen.findByText('signed-out');
    expect(client.getQueryData(['analytics'])).toBeDefined();

    await userEvent.click(screen.getByRole('button', { name: 'sign in' }));

    await waitFor(() => expect(client.getQueryData(['analytics'])).toBeUndefined());
    expect(client.getQueryData(['workflows', 25, 0, 'all'])).toBeUndefined();
  });

  it('clears cached queries on sign out', async () => {
    const client = seededClient();
    harness(client);
    await screen.findByText('demo@agentflow.local');

    await userEvent.click(screen.getByRole('button', { name: 'sign out' }));

    await waitFor(() => expect(client.getQueryData(['analytics'])).toBeUndefined());
    expect(screen.getByTestId('state')).toHaveTextContent('signed-out');
  });

  it('drops the local session even when the logout request fails', async () => {
    server.use(http.post('/api/auth/logout', () => HttpResponse.error()));
    const client = new QueryClient();
    harness(client);
    await screen.findByText('demo@agentflow.local');

    await userEvent.click(screen.getByRole('button', { name: 'sign out' }));

    await waitFor(() => expect(screen.getByTestId('state')).toHaveTextContent('signed-out'));
    expect(getAccessToken()).toBeNull();
  });

  it('serves the newly signed-in identity, not the cached one', async () => {
    server.use(
      http.post('/api/auth/refresh', () => new HttpResponse(null, { status: 401 })),
      http.post('/api/auth/login', () =>
        HttpResponse.json({ access_token: 'admin-token', token_type: 'bearer', user: ADMIN }),
      ),
    );
    const client = seededClient();
    client.setQueryData(['me'], USER);
    harness(client);
    await screen.findByText('signed-out');

    await userEvent.click(screen.getByRole('button', { name: 'sign in' }));

    expect(await screen.findByText(ADMIN.email)).toBeInTheDocument();
    expect(client.getQueryData(['me'])).toBeUndefined();
  });
});
