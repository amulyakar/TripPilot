/**
 * Session state.
 *
 * On mount this attempts a silent refresh. That is the price of keeping the
 * access token out of storage: the token itself does not survive a reload, but
 * the httpOnly refresh cookie does, so the session is rebuilt from it.
 */

import { useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import { api, refreshAccessToken, setAccessToken, setOnAuthLost } from '../api/client';
import type { LoginResponse, User } from '../api/types';

interface AuthValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (name: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const queryClient = useQueryClient();

  useEffect(() => {
    let cancelled = false;

    setOnAuthLost(() => {
      setAccessToken(null);
      setUser(null);
    });

    (async () => {
      const token = await refreshAccessToken();
      if (cancelled) return;
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const me = await api.get<User>('/api/auth/me');
        if (!cancelled) setUser(me.data);
      } catch {
        if (!cancelled) setAccessToken(null);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
      setOnAuthLost(null);
    };
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const response = await api.post<LoginResponse>('/api/auth/login', {
        email,
        password,
      });
      // Drop every cached query before the new identity renders. The client
      // is a module singleton, so without this the incoming user sees the
      // previous one's dashboard, history and analytics served synchronously
      // from cache — the backend isolation is correct, the cache is not.
      queryClient.clear();
      setAccessToken(response.data.access_token);
      setUser(response.data.user);
    },
    [queryClient],
  );

  const register = useCallback(
    async (name: string, email: string, password: string) => {
      await api.post('/api/auth/register', { name, email, password });
      await login(email, password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    try {
      await api.post('/api/auth/logout');
    } catch {
      // A logout that throws is worse than one that quietly succeeds: the
      // local session must be dropped either way, and both callers navigate
      // afterwards.
    } finally {
      queryClient.clear();
      setAccessToken(null);
      setUser(null);
    }
  }, [queryClient]);

  const value = useMemo(
    () => ({ user, loading, login, register, logout }),
    [user, loading, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used inside an AuthProvider');
  }
  return context;
}
