import { http, HttpResponse } from 'msw';
import { beforeEach, describe, expect, it } from 'vitest';

import { server } from '../test/server';
import { api, errorMessage, getAccessToken, setAccessToken } from './client';

describe('api client', () => {
  beforeEach(() => setAccessToken(null));

  it('attaches the bearer token to requests', async () => {
    setAccessToken('abc123');
    let seen: string | null = null;
    server.use(
      http.get('/api/probe', ({ request }) => {
        seen = request.headers.get('authorization');
        return HttpResponse.json({ ok: true });
      }),
    );

    await api.get('/api/probe');
    expect(seen).toBe('Bearer abc123');
  });

  it('sends no Authorization header when there is no token', async () => {
    let seen: string | null = 'unset';
    server.use(
      http.get('/api/probe', ({ request }) => {
        seen = request.headers.get('authorization');
        return HttpResponse.json({ ok: true });
      }),
    );

    await api.get('/api/probe');
    expect(seen).toBeNull();
  });

  it('refreshes once on a 401 and retries the original request', async () => {
    let attempts = 0;
    let refreshes = 0;
    server.use(
      http.post('/api/auth/refresh', () => {
        refreshes += 1;
        return HttpResponse.json({ access_token: 'fresh-token' });
      }),
      http.get('/api/protected', ({ request }) => {
        attempts += 1;
        if (request.headers.get('authorization') !== 'Bearer fresh-token') {
          return new HttpResponse(null, { status: 401 });
        }
        return HttpResponse.json({ ok: true });
      }),
    );

    const response = await api.get('/api/protected');
    expect(response.data).toEqual({ ok: true });
    expect(attempts).toBe(2);
    expect(refreshes).toBe(1);
    expect(getAccessToken()).toBe('fresh-token');
  });

  it('does not loop when the refresh itself fails', async () => {
    let attempts = 0;
    let refreshes = 0;
    server.use(
      http.post('/api/auth/refresh', () => {
        refreshes += 1;
        return new HttpResponse(null, { status: 401 });
      }),
      http.get('/api/protected', () => {
        attempts += 1;
        return new HttpResponse(null, { status: 401 });
      }),
    );

    await expect(api.get('/api/protected')).rejects.toBeTruthy();
    expect(attempts).toBe(1);
    expect(refreshes).toBe(1);
    expect(getAccessToken()).toBeNull();
  });

  it('shares a single refresh between concurrent 401s', async () => {
    // Two parallel refreshes would look like refresh-token replay to the
    // server and revoke the whole family.
    let refreshes = 0;
    server.use(
      http.post('/api/auth/refresh', () => {
        refreshes += 1;
        return HttpResponse.json({ access_token: 'fresh-token' });
      }),
      http.get('/api/a', ({ request }) =>
        request.headers.get('authorization') === 'Bearer fresh-token'
          ? HttpResponse.json({ ok: 'a' })
          : new HttpResponse(null, { status: 401 }),
      ),
      http.get('/api/b', ({ request }) =>
        request.headers.get('authorization') === 'Bearer fresh-token'
          ? HttpResponse.json({ ok: 'b' })
          : new HttpResponse(null, { status: 401 }),
      ),
    );

    const [a, b] = await Promise.all([api.get('/api/a'), api.get('/api/b')]);
    expect([a.data, b.data]).toEqual([{ ok: 'a' }, { ok: 'b' }]);
    expect(refreshes).toBe(1);
  });

  it('does not attempt a refresh when login itself returns 401', async () => {
    let refreshes = 0;
    server.use(
      http.post('/api/auth/refresh', () => {
        refreshes += 1;
        return HttpResponse.json({ access_token: 'x' });
      }),
      http.post('/api/auth/login', () => new HttpResponse(null, { status: 401 })),
    );

    await expect(api.post('/api/auth/login', {})).rejects.toBeTruthy();
    expect(refreshes).toBe(0);
  });

  it('never writes the access token to browser storage', async () => {
    setAccessToken('super-secret-jwt');
    expect(JSON.stringify(localStorage)).not.toContain('super-secret-jwt');
    expect(JSON.stringify(sessionStorage)).not.toContain('super-secret-jwt');
    expect(document.cookie).not.toContain('super-secret-jwt');
  });
});

describe('errorMessage', () => {
  it('reads the API detail string', async () => {
    server.use(
      http.get('/api/boom', () =>
        HttpResponse.json({ detail: 'That was blocked.' }, { status: 400 }),
      ),
    );
    try {
      await api.get('/api/boom');
      expect.unreachable();
    } catch (error) {
      expect(errorMessage(error)).toBe('That was blocked.');
    }
  });

  it('flattens pydantic validation lists', async () => {
    server.use(
      http.get('/api/boom', () =>
        HttpResponse.json(
          { detail: [{ msg: 'field required' }, { msg: 'too short' }] },
          { status: 422 },
        ),
      ),
    );
    try {
      await api.get('/api/boom');
      expect.unreachable();
    } catch (error) {
      expect(errorMessage(error)).toBe('field required, too short');
    }
  });

  it('explains a lockout', async () => {
    server.use(http.get('/api/boom', () => new HttpResponse(null, { status: 429 })));
    try {
      await api.get('/api/boom');
      expect.unreachable();
    } catch (error) {
      expect(errorMessage(error)).toMatch(/too many/i);
    }
  });

  it('falls back for a non-HTTP error', () => {
    expect(errorMessage(new Error('nope'), 'fallback')).toBe('fallback');
  });
});
