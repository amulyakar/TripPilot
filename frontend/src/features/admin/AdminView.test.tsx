import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { ADMIN, USER, server } from '@/test/server';
import { renderApp } from '@/test/utils';
import { toast } from '@/ui';

import { AUDIT_EVENTS, eventMeta, formatAuditTime } from './admin';
import { AdminView } from './AdminView';

beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.setPointerCapture ??= () => {};
});

afterEach(() => vi.restoreAllMocks());

const HEALTH = {
  mongodb: true,
  users: 3,
  active_sessions: 5,
  trips: 12,
  bookings: 9,
  audit_entries: 48,
  blocked_requests: 2,
};

const STUDENT = { ...USER, user_id: 'u2', name: 'Student Reviewer', email: 'student@trippilot.app' };
const AUDIT = [
  {
    _id: 'e1',
    event: 'booking_confirmed',
    user_id: 'u1',
    detail: 'wf-1: flight + hotel',
    ip: '127.0.0.1',
    created_at: '2026-11-15T10:05:09Z',
  },
  {
    _id: 'e2',
    event: 'trip_blocked',
    user_id: null,
    detail: 'score=0.9996',
    ip: '203.0.113.7',
    created_at: '2026-11-15T09:00:00.123000Z',
  },
  {
    _id: 'e3',
    event: 'brand_new_event',
    user_id: 'ghost-user-123456',
    detail: null,
    ip: null,
    created_at: '2026-11-15T08:00:00Z',
  },
];

/** Sign in as the admin and serve the admin endpoints. */
function asAdmin(extra: Parameters<typeof server.use> = []) {
  // Handlers given first win, so a test's own handler overrides the defaults below.
  server.use(
    ...extra,
    http.get('/api/auth/me', () => HttpResponse.json(ADMIN)),
    http.get('/api/admin/users', () => HttpResponse.json({ items: [USER, ADMIN, STUDENT] })),
    http.get('/api/admin/health', () => HttpResponse.json(HEALTH)),
    http.get('/api/admin/audit', ({ request }) => {
      const event = new URL(request.url).searchParams.get('event');
      return HttpResponse.json({ items: event ? AUDIT.filter((e) => e.event === event) : AUDIT });
    }),
  );
}

describe('AdminView health', () => {
  it('shows the travel health summary, with blocked requests flagged', async () => {
    asAdmin();
    renderApp(<AdminView />);

    expect(await screen.findByText('Connected')).toBeInTheDocument();
    const tile = (id: string) => document.querySelector(`[data-health="${id}"]`) as HTMLElement;
    expect(within(tile('users')).getByText('3')).toBeInTheDocument();
    expect(within(tile('sessions')).getByText('5')).toBeInTheDocument();
    expect(within(tile('trips')).getByText('12')).toBeInTheDocument();
    expect(within(tile('bookings')).getByText('9')).toBeInTheDocument();
    expect(within(tile('audit')).getByText('48')).toBeInTheDocument();
    expect(within(tile('blocked')).getByText('2')).toBeInTheDocument();
    expect(within(tile('blocked')).getByText('2')).toHaveClass('text-warning');
    expect(document.body.textContent ?? '').not.toMatch(/\b(tokens?|models?|llm|quarantined|agents?)\b/i);
  });

  it('shows a database-down state and an error with retry', async () => {
    let calls = 0;
    asAdmin([
      http.get('/api/admin/health', () => {
        calls += 1;
        return calls === 1 ? HttpResponse.json({}, { status: 500 }) : HttpResponse.json({ ...HEALTH, mongodb: false });
      }),
    ]);
    renderApp(<AdminView />);
    const retry = await screen.findByRole('button', { name: /try again/i });
    await userEvent.click(retry);
    expect(await screen.findByText('Down')).toBeInTheDocument();
  });
});

describe('Users table', () => {
  it('lists users and searches them', async () => {
    asAdmin();
    renderApp(<AdminView />);
    const table = await screen.findByRole('table', { name: /users/i });
    expect(within(table).getAllByRole('row')).toHaveLength(4); // header + 3

    await userEvent.type(screen.getByRole('searchbox', { name: /search users/i }), 'student');
    expect(within(table).getAllByRole('row')).toHaveLength(2);
    expect(within(table).getByText('Student Reviewer')).toBeInTheDocument();

    await userEvent.clear(screen.getByRole('searchbox', { name: /search users/i }));
    await userEvent.type(screen.getByRole('searchbox', { name: /search users/i }), 'nobody-here');
    expect(await screen.findByText(/no user matches/i)).toBeInTheDocument();
  });

  it('asks before changing a role, and only then sends the change', async () => {
    let patched: { id: string; body: unknown } | null = null;
    asAdmin([
      http.patch('/api/admin/users/:id', async ({ params, request }) => {
        patched = { id: String(params.id), body: await request.json() };
        return HttpResponse.json({ ...STUDENT, role: 'admin' });
      }),
    ]);
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderApp(<AdminView />);

    await userEvent.click(await screen.findByRole('switch', { name: /administrator access for student reviewer/i }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Make Student Reviewer an administrator?')).toBeInTheDocument();
    expect(patched).toBeNull();

    await userEvent.click(within(dialog).getByRole('button', { name: 'Make administrator' }));
    await waitFor(() => expect(patched).not.toBeNull());
    expect(patched).toEqual({ id: 'u2', body: { role: 'admin' } });
    await waitFor(() => expect(success).toHaveBeenCalledWith('Account updated', expect.anything()));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('confirms a deactivation, and cancelling sends nothing', async () => {
    const patches: unknown[] = [];
    asAdmin([
      http.patch('/api/admin/users/:id', async ({ request }) => {
        patches.push(await request.json());
        return HttpResponse.json({ ...STUDENT, is_active: false });
      }),
    ]);
    renderApp(<AdminView />);

    const toggle = await screen.findByRole('switch', { name: /account active for student reviewer/i });
    await userEvent.click(toggle);
    let dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Deactivate Student Reviewer?')).toBeInTheDocument();
    expect(within(dialog).getByText(/not be able to sign in until you reactivate/i)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(patches).toHaveLength(0);

    await userEvent.click(toggle);
    dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => expect(patches).toEqual([{ is_active: false }]));
  });

  it('locks the person’s own row and the last administrator', async () => {
    asAdmin();
    renderApp(<AdminView />);
    // ADMIN is both the signed-in user and the only administrator.
    const own = await screen.findByRole('switch', { name: /administrator access for admin/i });
    expect(own).toBeDisabled();
    expect(screen.getByRole('switch', { name: /account active for admin/i })).toBeDisabled();
    expect(screen.getByText('You')).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: /administrator access for demo user/i })).toBeEnabled();
  });

  it('says what went wrong when the change is refused', async () => {
    asAdmin([http.patch('/api/admin/users/:id', () => HttpResponse.json({ detail: 'User not found' }, { status: 404 }))]);
    const failure = vi.spyOn(toast, 'error').mockImplementation(() => 'id');
    renderApp(<AdminView />);
    await userEvent.click(await screen.findByRole('switch', { name: /account active for student reviewer/i }));
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() =>
      expect(failure).toHaveBeenCalledWith('Could not update the account', { description: 'User not found' }),
    );
  });

  it('shows a skeleton, an empty state and an error', async () => {
    asAdmin([http.get('/api/admin/users', () => HttpResponse.json({ items: [] }))]);
    renderApp(<AdminView />);
    expect(await screen.findByText('No users yet')).toBeInTheDocument();
  });

  it('shows an error with retry', async () => {
    let calls = 0;
    asAdmin([
      http.get('/api/admin/users', () => {
        calls += 1;
        return calls === 1 ? HttpResponse.json({}, { status: 500 }) : HttpResponse.json({ items: [USER, ADMIN] });
      }),
    ]);
    renderApp(<AdminView />);
    await userEvent.click(await screen.findByRole('button', { name: /try again/i }));
    expect(await screen.findByRole('table', { name: /users/i })).toBeInTheDocument();
  });
});

describe('Audit log', () => {
  async function openAudit() {
    renderApp(<AdminView />);
    await userEvent.click(await screen.findByRole('tab', { name: /audit log/i }));
  }

  it('shows events with friendly labels, mono UTC times and who did them', async () => {
    asAdmin();
    await openAudit();

    const table = await screen.findByRole('table', { name: /audit log/i });
    expect(within(table).getAllByRole('row')).toHaveLength(4);

    const confirmed = table.querySelector('[data-event="booking_confirmed"]') as HTMLElement;
    expect(within(confirmed).getByText('Booking confirmed')).toBeInTheDocument();
    expect(within(confirmed).getByText('2026-11-15 10:05:09')).toHaveClass('font-mono');
    expect(within(confirmed).getByText('Demo User')).toBeInTheDocument();

    const blocked = table.querySelector('[data-event="trip_blocked"]') as HTMLElement;
    expect(within(blocked).getByText('Trip blocked')).toBeInTheDocument();
    expect(within(blocked).getByText('System')).toBeInTheDocument();
    expect(within(blocked).getByText('2026-11-15 09:00:00')).toBeInTheDocument();

    const unknown = table.querySelector('[data-event="brand_new_event"]') as HTMLElement;
    expect(within(unknown).getByText('Brand new event')).toBeInTheDocument();
    expect(within(unknown).getByText('…123456')).toBeInTheDocument();
  });

  it('filters by event type on the server', async () => {
    const asked: (string | null)[] = [];
    asAdmin([
      http.get('/api/admin/audit', ({ request }) => {
        const event = new URL(request.url).searchParams.get('event');
        asked.push(event);
        return HttpResponse.json({ items: event ? AUDIT.filter((e) => e.event === event) : AUDIT });
      }),
    ]);
    await openAudit();
    await screen.findByRole('table', { name: /audit log/i });

    await userEvent.click(screen.getByRole('combobox', { name: /filter by event/i }));
    await userEvent.click(await screen.findByRole('option', { name: 'Trip blocked' }));

    await waitFor(() => expect(asked).toContain('trip_blocked'));
    await waitFor(() => expect(within(screen.getByRole('table', { name: /audit log/i })).getAllByRole('row')).toHaveLength(2));
  });

  it('has an empty state for a filter with no events', async () => {
    asAdmin([http.get('/api/admin/audit', () => HttpResponse.json({ items: [] }))]);
    await openAudit();
    expect(await screen.findByText('The log is empty')).toBeInTheDocument();
  });

  it('shows an error with retry', async () => {
    let calls = 0;
    asAdmin([
      http.get('/api/admin/audit', () => {
        calls += 1;
        return calls === 1 ? HttpResponse.json({}, { status: 500 }) : HttpResponse.json({ items: AUDIT });
      }),
    ]);
    await openAudit();
    await userEvent.click(await screen.findByRole('button', { name: /try again/i }));
    expect(await screen.findByRole('table', { name: /audit log/i })).toBeInTheDocument();
  });
});

describe('access', () => {
  it('shows a calm admins-only panel to a non-admin, without calling the admin endpoints', async () => {
    let adminCalls = 0;
    server.use(
      http.get('/api/admin/users', () => ((adminCalls += 1), HttpResponse.json({ items: [] }))),
      http.get('/api/admin/health', () => ((adminCalls += 1), HttpResponse.json(HEALTH))),
    );
    renderApp(<AdminView />);
    expect(await screen.findByText(/this page is for administrators/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to planning/i })).toHaveAttribute('href', '/');
    expect(adminCalls).toBe(0);
  });

  it('handles a 403 from the server gracefully', async () => {
    asAdmin([http.get('/api/admin/users', () => HttpResponse.json({ detail: 'Admin access required' }, { status: 403 }))]);
    renderApp(<AdminView />);
    expect(await screen.findByText(/this page is for administrators/i)).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /audit log/i })).not.toBeInTheDocument();
  });
});

describe('event wording', () => {
  it('has a label and tone for every travel and security event', () => {
    for (const name of [
      'register', 'login_success', 'login_failed', 'login_locked', 'logout', 'session_revoked', 'token_reuse_detected',
      'password_changed', 'profile_updated', 'trip_requested', 'trip_blocked', 'booking_confirmed', 'booking_failed',
      'booking_refused', 'booking_denied', 'content_quarantined', 'admin_user_updated',
    ]) {
      expect(AUDIT_EVENTS[name], name).toBeDefined();
      expect(AUDIT_EVENTS[name].label.length).toBeGreaterThan(3);
    }
    expect(eventMeta('login_failed').tone).toBe('warning');
    expect(eventMeta('booking_confirmed').tone).toBe('success');
    expect(eventMeta('token_reuse_detected').tone).toBe('danger');
  });

  it('understands names an older server used, and formats times in UTC', () => {
    expect(eventMeta('login_ok').label).toBe('Signed in');
    expect(eventMeta('injection_blocked').label).toBe('Trip blocked');
    expect(formatAuditTime('2026-11-15T15:18:11.174000Z')).toBe('2026-11-15 15:18:11');
    expect(formatAuditTime('2026-11-15 15:18:11')).toBe('2026-11-15 15:18:11');
    expect(formatAuditTime(null)).toBe('—');
  });
});
