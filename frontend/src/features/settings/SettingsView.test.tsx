import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router-dom';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { server, USER } from '@/test/server';
import { renderApp } from '@/test/utils';
import { setTheme, toast } from '@/ui';

import { AppearanceCard } from './AppearanceCard';
import { PasswordCard } from './PasswordCard';
import { ProfileCard } from './ProfileCard';
import { SessionsCard } from './SessionsCard';
import { SettingsView } from './SettingsView';
import { SystemStatusCard } from './SystemStatusCard';
import { TravelProfileCard } from './TravelProfileCard';

beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.setPointerCapture ??= () => {};
});

function renderCard(ui: React.ReactElement) {
  return renderApp(
    <Routes>
      <Route path="/settings" element={ui} />
      <Route path="/login" element={<p>Login page</p>} />
    </Routes>,
    { route: '/settings' },
  );
}

const READY = {
  status: 'ready',
  mongodb: true,
  providers: { serpapi: true, duffel: true, liteapi: false, geoapify: true },
  sandbox_only: true,
  auto_book: false,
  booking_available: false,
};

const me = (over: Record<string, unknown> = {}) => ({
  ...USER,
  profile: { home: { city: 'Delhi', iata: 'DEL', country_code: 'IN' }, phone: null },
  preferences: { currency: 'INR', interests: ['food'], default_travellers: 2, default_budget: 60000 },
  ...over,
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ProfileCard', () => {
  it('shows who is signed in', async () => {
    renderCard(<ProfileCard />);
    expect(await screen.findByRole('heading', { name: 'Demo User' })).toBeInTheDocument();
    expect(screen.getByText('demo@agentflow.local')).toBeInTheDocument();
    expect(screen.getByText('Traveller')).toBeInTheDocument();
    expect(screen.getByText('1 November 2026')).toBeInTheDocument();
  });
});

describe('PasswordCard', () => {
  async function fill(current: string, next: string, confirm: string) {
    const user = userEvent.setup();
    if (current) await user.type(screen.getByLabelText('Current password'), current);
    if (next) await user.type(screen.getByLabelText('New password'), next);
    if (confirm) await user.type(screen.getByLabelText('Confirm new password'), confirm);
    return user;
  }

  it('explains what is missing when submitted empty, and sends nothing', async () => {
    let posted = false;
    server.use(http.post('/api/auth/password', () => ((posted = true), HttpResponse.json({ status: 'ok' }))));
    renderCard(<PasswordCard />);
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }));

    expect(await screen.findByText('Enter your current password.')).toBeInTheDocument();
    expect(screen.getByText('Choose a new password.')).toBeInTheDocument();
    expect(screen.getByText('Type the new password again.')).toBeInTheDocument();
    expect(posted).toBe(false);
  });

  it('checks length and that the two entries match', async () => {
    renderCard(<PasswordCard />);
    const user = await fill('old-password-1', 'short', 'different');
    await user.click(screen.getByRole('button', { name: 'Change password' }));
    expect(await screen.findByText(/use at least 8 characters/i)).toBeInTheDocument();
    expect(screen.getByText('The two passwords do not match.')).toBeInTheDocument();
    expect(screen.getByLabelText('New password')).toHaveAttribute('aria-invalid', 'true');
  });

  it('refuses a new password that equals the current one', async () => {
    renderCard(<PasswordCard />);
    const user = await fill('same-password-1', 'same-password-1', 'same-password-1');
    await user.click(screen.getByRole('button', { name: 'Change password' }));
    expect(await screen.findByText(/different from your current one/i)).toBeInTheDocument();
  });

  it('shows a strength hint while typing and can reveal the passwords', async () => {
    renderCard(<PasswordCard />);
    const user = await fill('', 'correct horse battery 9!', '');
    expect(screen.getByRole('progressbar', { name: /password strength/i })).toBeInTheDocument();
    expect(screen.getByLabelText('New password')).toHaveAttribute('type', 'password');
    await user.click(screen.getByRole('button', { name: /show passwords/i }));
    expect(screen.getByLabelText('New password')).toHaveAttribute('type', 'text');
  });

  it('changes the password, toasts, keeps this device signed in and clears the form', async () => {
    let body: unknown;
    let loggedOut = false;
    server.use(
      http.post('/api/auth/password', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ status: 'ok', message: 'Your other devices have been signed out' });
      }),
      http.post('/api/auth/logout', () => ((loggedOut = true), HttpResponse.json({ status: 'ok' }))),
    );
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderCard(<PasswordCard />);
    const user = await fill('old-password-1', 'a-new-password-9', 'a-new-password-9');
    await user.click(screen.getByRole('button', { name: 'Change password' }));

    await waitFor(() => expect(success).toHaveBeenCalled());
    expect(body).toEqual({ current_password: 'old-password-1', new_password: 'a-new-password-9' });
    expect(success).toHaveBeenCalledWith('Password changed', expect.objectContaining({ description: expect.stringMatching(/other devices/i) }));
    // Only the OTHER devices are signed out: this one stays, and nothing redirects to sign-in.
    expect(loggedOut).toBe(false);
    expect(screen.queryByText('Login page')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Current password')).toHaveValue('');
  });

  it('puts a wrong current password on its own field', async () => {
    server.use(
      http.post('/api/auth/password', () => HttpResponse.json({ detail: 'Current password is incorrect' }, { status: 401 })),
    );
    renderCard(<PasswordCard />);
    const user = await fill('wrong-password', 'a-new-password-9', 'a-new-password-9');
    await user.click(screen.getByRole('button', { name: 'Change password' }));
    expect(await screen.findByText('Current password is incorrect')).toBeInTheDocument();
    expect(screen.getByLabelText('Current password')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.queryByText('Login page')).not.toBeInTheDocument();
  });

  it('shows the server’s reason when the new password is rejected', async () => {
    server.use(
      http.post('/api/auth/password', () => HttpResponse.json({ detail: 'That password is too common; choose another' }, { status: 400 })),
    );
    renderCard(<PasswordCard />);
    const user = await fill('old-password-1', 'password123', 'password123');
    await user.click(screen.getByRole('button', { name: 'Change password' }));
    expect(await screen.findByText(/too common/i)).toBeInTheDocument();
  });
});

describe('AppearanceCard', () => {
  beforeEach(() => setTheme('dark'));
  afterEach(() => setTheme('dark'));

  it('switches the theme and remembers it', async () => {
    renderCard(<AppearanceCard />);
    expect(screen.getByRole('radio', { name: 'Dark' })).toHaveAttribute('aria-checked', 'true');

    await userEvent.click(screen.getByRole('radio', { name: 'Light' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    expect(screen.getByRole('radio', { name: 'Light' })).toHaveAttribute('aria-checked', 'true');
    expect(window.localStorage.getItem('trippilot-theme')).toBe('light');
    expect(screen.getByText(/showing the/i)).toHaveTextContent('light theme');

    await userEvent.click(screen.getByRole('radio', { name: 'System' }));
    expect(screen.getByText(/following your device/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('radio', { name: 'Dark' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
  });
});

describe('SystemStatusCard', () => {
  it('explains each setting in plain words', async () => {
    server.use(http.get('/health/ready', () => HttpResponse.json(READY)));
    renderCard(<SystemStatusCard />);

    expect(screen.getByRole('status', { name: /loading system status/i })).toBeInTheDocument();
    expect(await screen.findByText('Ready')).toBeInTheDocument();

    const fact = (id: string) => document.querySelector(`[data-fact="${id}"]`) as HTMLElement;
    expect(within(fact('database')).getByText('Connected')).toBeInTheDocument();
    expect(within(fact('sandbox')).getByText('On')).toBeInTheDocument();
    expect(within(fact('sandbox')).getByText(/no real money can move/i)).toBeInTheDocument();
    expect(within(fact('autobook')).getByText('Off')).toBeInTheDocument();
    expect(within(fact('autobook')).getByText(/asks you to approve each booking/i)).toBeInTheDocument();
    expect(within(fact('booking')).getByText('No')).toBeInTheDocument();
    expect(within(fact('booking')).getByText(/trips are still planned, just not booked/i)).toBeInTheDocument();
  });

  it('lists providers as set up or not, never showing a key', async () => {
    server.use(http.get('/health/ready', () => HttpResponse.json(READY)));
    renderCard(<SystemStatusCard />);
    await screen.findByText('Ready');

    const provider = (key: string) => document.querySelector(`[data-provider="${key}"]`) as HTMLElement;
    expect(within(provider('serpapi')).getByText('Set up')).toBeInTheDocument();
    expect(within(provider('liteapi')).getByText('Not set up')).toBeInTheDocument();
    expect(within(provider('liteapi')).getByText(/planned without a hotel/i)).toBeInTheDocument();
    expect(screen.getByText(/3 of 4 set up/i)).toBeInTheDocument();
    expect(document.body.textContent ?? '').not.toMatch(/\b(groq|tokens?|models?|agents?)\b/i);
  });

  it('says plainly when live keys are allowed or the database is down', async () => {
    server.use(
      http.get('/health/ready', () =>
        HttpResponse.json({ ...READY, status: 'degraded', mongodb: false, sandbox_only: false, booking_available: true }),
      ),
    );
    renderCard(<SystemStatusCard />);
    expect(await screen.findByText('Degraded')).toBeInTheDocument();
    expect(screen.getByText(/could be charged for real/i)).toBeInTheDocument();
    expect(screen.getByText('Not reachable')).toBeInTheDocument();
  });

  it('shows a friendly error and retries', async () => {
    let calls = 0;
    server.use(
      http.get('/health/ready', () => {
        calls += 1;
        return calls === 1 ? HttpResponse.json({}, { status: 503 }) : HttpResponse.json(READY);
      }),
    );
    renderCard(<SystemStatusCard />);
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByText('Ready')).toBeInTheDocument();
  });
});

const SESSIONS = {
  items: [
    {
      session_id: 's-old',
      current: false,
      device: { user_agent: 'x', browser: 'Safari', os: 'iOS', ip: '203.0.113.9' },
      created_at: '2026-11-10T09:00:00Z',
      last_seen_at: '2026-11-14T09:00:00Z',
      expires_at: '2026-12-10T09:00:00Z',
    },
    {
      session_id: 's-here',
      current: true,
      device: { user_agent: 'y', browser: 'Chrome', os: 'Windows', ip: '127.0.0.1' },
      created_at: '2026-11-15T09:00:00Z',
      last_seen_at: '2026-11-15T09:30:00Z',
      expires_at: '2026-12-15T09:00:00Z',
    },
  ],
};

describe('SessionsCard', () => {
  it('lists devices with this one first and labelled', async () => {
    server.use(http.get('/api/auth/sessions', () => HttpResponse.json(SESSIONS)));
    renderCard(<SessionsCard />);

    const rows = await screen.findAllByRole('listitem');
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent('Chrome on Windows');
    expect(rows[0]).toHaveTextContent('This device');
    expect(within(rows[0]).queryByRole('button')).not.toBeInTheDocument();
    expect(rows[1]).toHaveTextContent('Safari on iOS');
    expect(rows[1]).toHaveTextContent(/last active/i);
    expect(rows[1]).toHaveTextContent('203.0.113.9');
  });

  it('signs one device out', async () => {
    let revoked = '';
    server.use(
      http.get('/api/auth/sessions', () => HttpResponse.json(SESSIONS)),
      http.delete('/api/auth/sessions/:id', ({ params }) => ((revoked = String(params.id)), HttpResponse.json({ status: 'revoked' }))),
    );
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderCard(<SessionsCard />);
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out Safari on iOS' }));

    await waitFor(() => expect(revoked).toBe('s-old'));
    await waitFor(() => expect(success).toHaveBeenCalledWith('Device signed out', expect.anything()));
  });

  it('asks before signing out everywhere else, then does it', async () => {
    let called = 0;
    server.use(
      http.get('/api/auth/sessions', () => HttpResponse.json(SESSIONS)),
      http.post('/api/auth/sessions/revoke-others', () => ((called += 1), HttpResponse.json({ revoked: 1 }))),
    );
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderCard(<SessionsCard />);
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out everywhere else' }));

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/sign out of every other device/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/this device stays signed in/i)).toBeInTheDocument();
    expect(called).toBe(0);

    await userEvent.click(within(dialog).getByRole('button', { name: 'Yes, sign them out' }));
    await waitFor(() => expect(called).toBe(1));
    await waitFor(() => expect(success).toHaveBeenCalledWith('Signed out 1 other device'));
  });

  it('cancelling the confirmation changes nothing', async () => {
    let called = 0;
    server.use(
      http.get('/api/auth/sessions', () => HttpResponse.json(SESSIONS)),
      http.post('/api/auth/sessions/revoke-others', () => ((called += 1), HttpResponse.json({ revoked: 1 }))),
    );
    renderCard(<SessionsCard />);
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out everywhere else' }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(called).toBe(0);
  });

  it('offers no bulk sign-out when this is the only device', async () => {
    server.use(http.get('/api/auth/sessions', () => HttpResponse.json({ items: [SESSIONS.items[1]] })));
    renderCard(<SessionsCard />);
    await screen.findByText('Chrome on Windows');
    expect(screen.queryByRole('button', { name: 'Sign out everywhere else' })).not.toBeInTheDocument();
  });

  it('stays calm when the server has no session endpoints', async () => {
    server.use(http.get('/api/auth/sessions', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })));
    renderCard(<SessionsCard />);
    expect(await screen.findByText('Device list not available')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows a skeleton first', () => {
    server.use(http.get('/api/auth/sessions', () => HttpResponse.json(SESSIONS)));
    renderCard(<SessionsCard />);
    expect(screen.getByRole('status', { name: /loading signed-in devices/i })).toBeInTheDocument();
  });
});

describe('TravelProfileCard', () => {
  it('fills the form from the account', async () => {
    server.use(http.get('/api/auth/me', () => HttpResponse.json(me())));
    renderCard(<TravelProfileCard />);

    expect(await screen.findByLabelText('Home city')).toHaveValue('Delhi');
    expect(screen.getByLabelText('Airport code')).toHaveValue('DEL');
    expect(screen.getByLabelText('Usual budget')).toHaveValue('60000');
    expect(screen.getByRole('button', { name: 'Food' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Beaches' })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByRole('button', { name: 'Save travel profile' })).toBeDisabled();
  });

  it('saves changes with a PATCH and a success toast', async () => {
    let body: unknown;
    server.use(
      http.get('/api/auth/me', () => HttpResponse.json(me())),
      http.patch('/api/auth/me', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(me());
      }),
    );
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderCard(<TravelProfileCard />);
    const user = userEvent.setup();

    const city = await screen.findByLabelText('Home city');
    await user.clear(city);
    await user.type(city, 'Mumbai');
    const code = screen.getByLabelText('Airport code');
    await user.clear(code);
    await user.type(code, 'bom');
    await user.click(screen.getByRole('button', { name: 'Beaches' }));
    await user.click(screen.getByRole('button', { name: /increase default travellers|\+/i }));
    await user.click(screen.getByRole('button', { name: 'Save travel profile' }));

    await waitFor(() => expect(body).toBeDefined());
    expect(body).toEqual({
      profile: { home: { city: 'Mumbai', iata: 'BOM', country_code: 'IN' }, phone: null },
      preferences: { currency: 'INR', interests: ['food', 'beaches'], default_travellers: 3, default_budget: 60000 },
    });
    await waitFor(() => expect(success).toHaveBeenCalledWith('Travel profile saved', expect.anything()));
  });

  it('shows validation and sends nothing for a bad airport code', async () => {
    let patched = false;
    server.use(
      http.get('/api/auth/me', () => HttpResponse.json(me())),
      http.patch('/api/auth/me', () => ((patched = true), HttpResponse.json(me()))),
    );
    renderCard(<TravelProfileCard />);
    const user = userEvent.setup();
    const code = await screen.findByLabelText('Airport code');
    await user.clear(code);
    await user.type(code, 'DE');
    await user.click(screen.getByRole('button', { name: 'Save travel profile' }));
    expect(await screen.findByText(/three letters, like DEL/i)).toBeInTheDocument();
    expect(patched).toBe(false);
  });

  it('reports a failed save without losing the form', async () => {
    server.use(
      http.get('/api/auth/me', () => HttpResponse.json(me())),
      http.patch('/api/auth/me', () => HttpResponse.json({ detail: 'Unsupported currency' }, { status: 400 })),
    );
    const failure = vi.spyOn(toast, 'error').mockImplementation(() => 'id');
    renderCard(<TravelProfileCard />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Beaches' }));
    await user.click(screen.getByRole('button', { name: 'Save travel profile' }));
    await waitFor(() =>
      expect(failure).toHaveBeenCalledWith('Could not save your travel profile', { description: 'Unsupported currency' }),
    );
    expect(screen.getByRole('button', { name: 'Beaches' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('hides itself when the server sends no profile at all', async () => {
    server.use(http.get('/api/auth/me', () => HttpResponse.json(USER)));
    renderCard(<TravelProfileCard />);
    await waitFor(() => expect(screen.queryByTestId('travel-profile')).not.toBeInTheDocument());
  });

  it('is calm when the account request fails', async () => {
    server.use(http.get('/api/auth/me', () => HttpResponse.json({ detail: 'nope' }, { status: 500 })));
    renderCard(<TravelProfileCard />);
    // The auth provider's own /me call also fails here, which is fine: this card has its own query.
    expect(await screen.findByText('Travel profile not available')).toBeInTheDocument();
  });
});

describe('SettingsView', () => {
  it('lays out every card', async () => {
    server.use(
      http.get('/api/auth/me', () => HttpResponse.json(me())),
      http.get('/api/auth/sessions', () => HttpResponse.json(SESSIONS)),
      http.get('/health/ready', () => HttpResponse.json(READY)),
    );
    renderCard(<SettingsView />);
    expect(await screen.findByRole('heading', { name: 'Demo User' })).toBeInTheDocument();
    expect(await screen.findByText('Travel profile')).toBeInTheDocument();
    expect(await screen.findByText('Signed-in devices')).toBeInTheDocument();
    expect(screen.getByText('Appearance')).toBeInTheDocument();
    expect(screen.getAllByText('Change password').length).toBeGreaterThan(0);
    expect(await screen.findByText('System status')).toBeInTheDocument();
  });
});
