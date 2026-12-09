import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { THEME_STORAGE_KEY, resetThemeStore, useTheme } from './useTheme';

function mockSystemPrefersLight(light: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: light && query.includes('light'),
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

describe('useTheme', () => {
  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
    mockSystemPrefersLight(false);
    resetThemeStore();
  });

  afterEach(() => {
    // Unmount first: resetting notifies subscribers, which must not happen outside act.
    cleanup();
    window.localStorage.clear();
    resetThemeStore();
  });

  it('is dark when nothing is stored, and applies it to <html>', () => {
    const { result } = renderHook(() => useTheme());
    expect(result.current.theme).toBe('dark');
    expect(result.current.resolved).toBe('dark');
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
  });

  it('reads a stored preference', () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, 'light');
    resetThemeStore();
    const { result } = renderHook(() => useTheme());
    expect(result.current.theme).toBe('light');
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
  });

  it('sets, persists and applies a theme', () => {
    const { result } = renderHook(() => useTheme());
    act(() => result.current.setTheme('light'));
    expect(result.current.resolved).toBe('light');
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
    expect(document.documentElement.style.colorScheme).toBe('light');
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light');
  });

  it('resolves "system" from the operating system', () => {
    mockSystemPrefersLight(true);
    const { result } = renderHook(() => useTheme());
    act(() => result.current.setTheme('system'));
    expect(result.current.theme).toBe('system');
    expect(result.current.resolved).toBe('light');

    mockSystemPrefersLight(false);
    act(() => result.current.setTheme('system'));
    expect(result.current.resolved).toBe('dark');
  });

  it('keeps working when storage throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    resetThemeStore();
    const { result } = renderHook(() => useTheme());
    expect(result.current.resolved).toBe('dark');
    expect(() => act(() => result.current.setTheme('light'))).not.toThrow();
    expect(result.current.resolved).toBe('light');
  });

  it('shares one value across components', () => {
    const a = renderHook(() => useTheme());
    const b = renderHook(() => useTheme());
    act(() => a.result.current.setTheme('light'));
    expect(b.result.current.resolved).toBe('light');
  });
});
