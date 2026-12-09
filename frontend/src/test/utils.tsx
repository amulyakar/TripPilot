import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderOptions } from '@testing-library/react';
import type { ReactElement, ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';

import { AuthProvider } from '../auth/AuthContext';

// jsdom does not implement window.scrollTo, which the router's ScrollRestoration calls on every
// navigation. Without a stub every routed test logs a "not implemented" error.
if (typeof window !== 'undefined') {
  window.scrollTo = (() => {}) as typeof window.scrollTo;
}

// React Router's data routers build `new Request(url, { signal })` on every navigation. Under jsdom the
// signal comes from jsdom's AbortController while Request is Node's, and Node rejects the mismatch
// ("Expected signal to be an instance of AbortSignal"), so no navigation can complete in a test.
// Dropping the signal is harmless here (nothing is aborted); `instanceof` keeps working for both classes.
if (typeof globalThis.Request === 'function' && !(globalThis.Request as unknown as { __signalSafe?: boolean }).__signalSafe) {
  const NativeRequest = globalThis.Request;
  class SignalSafeRequest extends NativeRequest {
    static __signalSafe = true;
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      if (init && 'signal' in init) {
        const { signal: _dropped, ...rest } = init;
        void _dropped;
        super(input, rest);
      } else {
        super(input, init);
      }
    }
    static [Symbol.hasInstance](value: unknown) {
      return value instanceof NativeRequest;
    }
  }
  globalThis.Request = SignalSafeRequest as unknown as typeof Request;
}

export function makeClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: 0, gcTime: 0, staleTime: 0 } },
  });
}

interface Options extends Omit<RenderOptions, 'wrapper'> {
  route?: string;
  withAuth?: boolean;
}

export function renderApp(ui: ReactElement, { route = '/', withAuth = true, ...rest }: Options = {}) {
  const client = makeClient();

  function Wrapper({ children }: { children: ReactNode }) {
    const inner = <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>;
    return (
      <QueryClientProvider client={client}>
        {withAuth ? <AuthProvider>{inner}</AuthProvider> : inner}
      </QueryClientProvider>
    );
  }

  return { client, ...render(ui, { wrapper: Wrapper, ...rest }) };
}
