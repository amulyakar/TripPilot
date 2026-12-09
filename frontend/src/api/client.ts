/**
 * The HTTP client.
 *
 * The access token lives in a module variable, never in localStorage or a
 * cookie this script can read. Script injected into the page therefore has
 * nothing durable to steal: the refresh token is httpOnly and the access token
 * dies with the tab. The cost is one silent refresh on page load, which
 * `AuthProvider` performs.
 *
 * A 401 triggers exactly one refresh attempt, and concurrent 401s share that
 * single attempt rather than stampeding the endpoint — which matters because
 * refresh tokens rotate, so two parallel refreshes would look like token
 * replay and revoke the whole family.
 */

import axios, { AxiosError, AxiosRequestConfig } from 'axios';

let accessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;
let onAuthLost: (() => void) | null = null;

/** Paths that must never trigger a refresh-and-retry. */
const NO_RETRY = ['/api/auth/refresh', '/api/auth/login', '/api/auth/register'];

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function setOnAuthLost(handler: (() => void) | null): void {
  onAuthLost = handler;
}

export const api = axios.create({
  // Relative: Vite proxies /api to the backend in development, and in
  // production both are served from the same origin.
  baseURL: '',
  withCredentials: true,
  timeout: 300_000,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

export async function refreshAccessToken(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = axios
      .post<{ access_token: string }>('/api/auth/refresh', {}, { withCredentials: true })
      .then((response) => {
        const token = response.data.access_token;
        setAccessToken(token);
        return token;
      })
      .catch(() => {
        setAccessToken(null);
        return null;
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

interface RetriedConfig extends AxiosRequestConfig {
  _retried?: boolean;
}

api.interceptors.response.use(undefined, async (error: AxiosError) => {
  const config = error.config as RetriedConfig | undefined;
  const status = error.response?.status;
  const url = config?.url ?? '';

  const skip =
    status !== 401 ||
    !config ||
    config._retried ||
    NO_RETRY.some((path) => url.includes(path));

  if (skip) {
    throw error;
  }

  config._retried = true;
  const token = await refreshAccessToken();
  if (!token) {
    onAuthLost?.();
    throw error;
  }
  config.headers = { ...config.headers, Authorization: `Bearer ${token}` };
  return api.request(config);
});

/**
 * Like `errorMessage`, but can also read an error body that arrived as a Blob.
 *
 * A request made with `responseType: 'blob'` — the PDF download — gets its
 * *error* response as a Blob too, so the JSON `detail` inside it is
 * unreachable synchronously and the user would see a generic message instead
 * of the real reason.
 */
export async function errorMessageAsync(
  error: unknown,
  fallback = 'Something went wrong.',
): Promise<string> {
  // Wholly defensive: a helper whose job is to explain a failure must never
  // become a second failure. When this threw, the caller's `catch` never
  // reached `setActionError` and the user saw nothing at all.
  try {
    if (axios.isAxiosError(error)) {
      const data: unknown = error.response?.data;
      // Depending on the adapter, a failed blob request surfaces its body as
      // a Blob, as raw text, or already parsed. Read whichever arrived.
      let text: string | null = null;
      const asBlob = data as { text?: unknown } | null;
      if (data && typeof asBlob?.text === 'function') {
        text = await (asBlob.text as () => Promise<string>)();
      } else if (typeof data === 'string') {
        text = data;
      }
      if (text) {
        try {
          const parsed = JSON.parse(text);
          if (typeof parsed?.detail === 'string' && parsed.detail) {
            return parsed.detail;
          }
        } catch {
          // Not JSON — plain text still beats the fallback.
          if (text.trim() && text.length < 300) return text.trim();
        }
      }
    }
  } catch {
    // Fall through to the synchronous reading.
  }
  return errorMessage(error, fallback);
}

/** Pull a human-readable message out of an API error. */
export function errorMessage(error: unknown, fallback = 'Something went wrong.'): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (Array.isArray(detail)) {
      return detail.map((d: { msg?: string }) => d.msg ?? 'Invalid input').join(', ');
    }
    if (typeof detail === 'string' && detail) {
      return detail;
    }
    if (!error.response) {
      return 'Cannot reach the server. Is the backend running on port 8000?';
    }
    if (error.response.status === 429) {
      return 'Too many attempts. Wait a few minutes and try again.';
    }
  }
  return fallback;
}
