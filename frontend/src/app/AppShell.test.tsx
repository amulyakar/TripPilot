import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthProvider } from '@/auth/AuthContext';
import { makeClient } from '@/test/utils';
import { resetThemeStore } from '@/ui/brand/useTheme';

import { routes } from './router';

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

function renderShell(path = '/') {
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

describe('AppShell', () => {
  beforeEach(() => {
    window.localStorage.clear();
    resetThemeStore();
  });

  it('offers the main places and marks the current one', async () => {
    renderShell('/trips');
    await screen.findByRole('heading', { name: 'Trips page' });
    const sidebar = screen.getAllByRole('navigation', { name: 'Main' })[0];
    for (const label of ['Plan', 'My trips', 'How it works', 'Insights', 'Settings']) {
      expect(sidebar.querySelector(`a[href]`)).not.toBeNull();
      expect(Array.from(sidebar.querySelectorAll('a')).some((a) => a.textContent?.includes(label) || a.getAttribute('aria-label') === label)).toBe(true);
    }
    const current = Array.from(document.querySelectorAll('a[aria-current="page"]'));
    expect(current.length).toBeGreaterThan(0);
    expect(current.every((a) => a.getAttribute('href') === '/trips')).toBe(true);
  });

  it('keeps My trips current on a trip page', async () => {
    renderShell('/trips/wf1');
    await screen.findByRole('heading', { name: 'Trip page' });
    expect(Array.from(document.querySelectorAll('a[aria-current="page"]')).every((a) => a.getAttribute('href') === '/trips')).toBe(true);
  });

  it('has a skip link and a focusable main landmark', async () => {
    renderShell('/');
    await screen.findByRole('heading', { name: 'Plan page' });
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main');
  });

  it('flips the theme from the top bar', async () => {
    renderShell('/');
    await screen.findByRole('heading', { name: 'Plan page' });
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    await userEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }));
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
    expect(window.localStorage.getItem('trippilot-theme')).toBe('light');
    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
  });

  it('opens the command palette with Ctrl+K, filters it and navigates', async () => {
    const router = renderShell('/');
    await screen.findByRole('heading', { name: 'Plan page' });
    await userEvent.keyboard('{Control>}k{/Control}');
    const dialog = await screen.findByRole('dialog', { name: 'Command palette' });
    expect(dialog).toBeInTheDocument();
    await userEvent.type(screen.getByRole('combobox'), 'insights');
    await userEvent.click(await screen.findByRole('option', { name: /Insights/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/insights'));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Command palette' })).toBeNull());
  });

  it('offers a typed route as "Plan X to Y" that opens the Plan page prefilled', async () => {
    const router = renderShell('/trips');
    await screen.findByRole('heading', { name: 'Trips page' });
    await userEvent.keyboard('{Control>}k{/Control}');
    await userEvent.type(await screen.findByRole('combobox'), 'pune to kochi');
    await userEvent.click(await screen.findByRole('option', { name: /Plan Pune to Kochi/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/'));
    expect(router.state.location.search).toBe('?from=Pune&to=Kochi');
  });

  it('switches the theme from the palette', async () => {
    renderShell('/');
    await screen.findByRole('heading', { name: 'Plan page' });
    await userEvent.keyboard('{Control>}k{/Control}');
    await userEvent.click(await screen.findByRole('option', { name: /Light theme/ }));
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
  });

  it('signs out from the user menu and lands on the login page', async () => {
    const router = renderShell('/');
    await screen.findByRole('heading', { name: 'Plan page' });
    await userEvent.click(screen.getByRole('button', { name: /Account menu for/ }));
    expect(await screen.findByText('demo@agentflow.local')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'));
    expect(await screen.findByRole('heading', { name: 'Welcome back' }, { timeout: 8000 })).toBeInTheDocument();
  }, 15000);
});
