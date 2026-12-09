import { useSyncExternalStore } from 'react';

export type Theme = 'system' | 'dark' | 'light';
export type ResolvedTheme = 'dark' | 'light';

export const THEME_STORAGE_KEY = 'trippilot-theme';
const THEME_COLOR: Record<ResolvedTheme, string> = { dark: '#0b1220', light: '#faf7f2' };

/**
 * Theme store. The preference ('system' | 'dark' | 'light') lives in localStorage (always
 * inside try/catch: it can throw in private windows); the resolved value is what is
 * written to `<html data-theme>`. An inline script in index.html applies the same logic
 * before first paint so there is no flash. With nothing stored the app is dark.
 */

function readStored(): Theme {
  try {
    const value = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (value === 'dark' || value === 'light' || value === 'system') return value;
  } catch {
    // Storage blocked: fall through to the default.
  }
  return 'dark';
}

function systemPrefersLight(): boolean {
  try {
    return window.matchMedia?.('(prefers-color-scheme: light)').matches ?? false;
  } catch {
    return false;
  }
}

function resolve(theme: Theme): ResolvedTheme {
  if (theme === 'system') return systemPrefersLight() ? 'light' : 'dark';
  return theme;
}

function apply(resolved: ResolvedTheme) {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  root.setAttribute('data-theme', resolved);
  root.style.colorScheme = resolved;
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', THEME_COLOR[resolved]);
}

interface Snapshot {
  theme: Theme;
  resolved: ResolvedTheme;
}

let snapshot: Snapshot | null = null;
const listeners = new Set<() => void>();
let mediaBound = false;

function getSnapshot(): Snapshot {
  if (!snapshot) {
    const theme = readStored();
    snapshot = { theme, resolved: resolve(theme) };
    apply(snapshot.resolved);
  }
  return snapshot;
}

function emit(next: Snapshot) {
  snapshot = next;
  apply(next.resolved);
  listeners.forEach((l) => l());
}

function bindMedia() {
  if (mediaBound || typeof window === 'undefined' || !window.matchMedia) return;
  mediaBound = true;
  const mql = window.matchMedia('(prefers-color-scheme: light)');
  mql.addEventListener?.('change', () => {
    const current = getSnapshot();
    if (current.theme === 'system') emit({ theme: 'system', resolved: resolve('system') });
  });
}

function subscribe(listener: () => void) {
  bindMedia();
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Set the preference, persist it, and apply it. Usable outside React (the command palette). */
export function setTheme(theme: Theme) {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Not persisted; the choice still applies for this session.
  }
  emit({ theme, resolved: resolve(theme) });
}

/** Re-read storage. Test helper: drops the cached snapshot. */
export function resetThemeStore() {
  snapshot = null;
  listeners.forEach((l) => l());
}

export function useTheme(): { theme: Theme; resolved: ResolvedTheme; setTheme: (theme: Theme) => void } {
  const current = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return { theme: current.theme, resolved: current.resolved, setTheme };
}
