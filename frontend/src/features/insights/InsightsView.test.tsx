import { renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { act } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { renderApp } from '@/test/utils';
import { server } from '@/test/server';

import { OLD_SHAPE_SUMMARY, travelSummary } from './fixtures';
import { InsightsView } from './InsightsView';
import { useChartTheme } from './useChartTheme';

// jsdom has no layout, so a ResponsiveContainer would measure 0 by 0 and draw nothing.
vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>();
  const React = await import('react');
  return {
    ...actual,
    ResponsiveContainer: ({ children, height }: { children: React.ReactElement; height?: number }) =>
      React.createElement(
        'div',
        { style: { width: 640, height: typeof height === 'number' ? height : 300 } },
        React.cloneElement(children as React.ReactElement<{ width: number; height: number }>, {
          width: 640,
          height: typeof height === 'number' ? height : 300,
        }),
      ),
  };
});

function serve(body: unknown, status = 200) {
  server.use(http.get('/api/analytics/summary', () => HttpResponse.json(body as object, { status })));
}

describe('InsightsView', () => {
  it('shows skeletons while loading', () => {
    serve(travelSummary());
    renderApp(<InsightsView />, { withAuth: false });
    expect(screen.getByRole('status', { name: /loading key figures/i })).toBeInTheDocument();
    expect(screen.getByRole('status', { name: /loading charts/i })).toBeInTheDocument();
  });

  it('shows the four key figures from the travel summary', async () => {
    serve(travelSummary());
    renderApp(<InsightsView />, { withAuth: false });

    const list = await screen.findByRole('list', { name: /key figures/i });
    const cards = list.querySelectorAll('[data-kpi]');
    expect(cards).toHaveLength(4);

    const trips = list.querySelector('[data-kpi="trips"]') as HTMLElement;
    expect(within(trips).getByText('6')).toBeInTheDocument();
    expect(within(trips).getByText(/4 booked, 0 planned only, 1 failed/)).toBeInTheDocument();

    const rate = list.querySelector('[data-kpi="booking"]') as HTMLElement;
    expect(within(rate).getByText('67%')).toBeInTheDocument();
    expect(within(rate).getByText(/plus 1 partly booked/)).toBeInTheDocument();

    const budget = list.querySelector('[data-kpi="budget"]') as HTMLElement;
    expect(within(budget).getByText('62,000')).toBeInTheDocument();
    expect(within(budget).getByText(/Typical trip: 4 nights, 2 travellers/)).toBeInTheDocument();
    expect(within(budget).getByText(/across currencies/)).toBeInTheDocument();

    const time = list.querySelector('[data-kpi="time"]') as HTMLElement;
    expect(within(time).getByText('38.4 s')).toBeInTheDocument();
  });

  it('lazy-loads the charts and gives each an accessible data table', async () => {
    serve(travelSummary());
    renderApp(<InsightsView />, { withAuth: false });

    const perDay = await screen.findByRole('table', { name: /trips started per day/i });
    const rows = within(perDay).getAllByRole('row');
    expect(rows.length).toBe(31); // header + 30 days

    const status = screen.getByRole('table', { name: /trips by outcome/i });
    expect(within(status).getByText('Booked')).toBeInTheDocument();
    expect(within(status).getByText('67%')).toBeInTheDocument();

    const destinations = screen.getByRole('table', { name: /trips per destination/i });
    expect(within(destinations).getByText('Goa, IN')).toBeInTheDocument();

    // The drawings themselves are hidden from assistive tech: the tables carry the data.
    // The first load of the chart library is slow when the whole suite runs in parallel.
    await waitFor(() => expect(document.querySelector('.recharts-wrapper')).not.toBeNull(), { timeout: 25_000 });
    expect(document.querySelector('.recharts-wrapper')?.closest('[aria-hidden="true"]')).not.toBeNull();
  }, 30_000);

  it('lists routes, interest chips with counts and the status legend as real text (the legend is visual; the table carries it for assistive tech)', async () => {
    serve(travelSummary());
    renderApp(<InsightsView />, { withAuth: false });

    const routes = await screen.findByRole('list', { name: /most planned routes/i });
    expect(within(routes).getAllByRole('listitem')).toHaveLength(3);
    expect(within(routes).getByText(/Delhi/)).toBeInTheDocument();

    const interests = screen.getByRole('list', { name: 'Interests' });
    const items = within(interests).getAllByRole('listitem');
    // Sorted by count: beaches (4) before food (3).
    expect(items[0]).toHaveTextContent('Beaches4');
    expect(items[1]).toHaveTextContent('Food3');

    const legend = screen.getByRole('list', { name: /outcome legend/i, hidden: true });
    expect(within(legend).getByText('Partly booked')).toBeInTheDocument();
  });

  it('compares budgeted and planned spend per currency and flags an overrun', async () => {
    serve(travelSummary());
    renderApp(<InsightsView />, { withAuth: false });

    const inr = await waitFor(() => {
      const el = document.querySelector('[data-currency="INR"]') as HTMLElement | null;
      expect(el).not.toBeNull();
      return el!;
    });
    expect(within(inr).getByText('₹3,72,000')).toBeInTheDocument();
    expect(within(inr).getByText('₹2,49,000')).toBeInTheDocument();
    expect(within(inr).getByText(/67% of the budget planned/)).toBeInTheDocument();

    const eur = document.querySelector('[data-currency="EUR"]') as HTMLElement;
    expect(within(eur).getByText(/over budget by 15%/i)).toBeInTheDocument();
  });

  it('never mentions tokens, models, calls or cost', async () => {
    serve(travelSummary());
    renderApp(<InsightsView />, { withAuth: false });
    await screen.findByRole('table', { name: /trips started per day/i });
    expect(document.body.textContent ?? '').not.toMatch(/\b(tokens?|models?|llm|notional|cost|agents?)\b/i);
  });

  it('shows the empty state, with a Plan a trip action, when there are no trips', async () => {
    serve(travelSummary({ trips: 0, booked: 0, partially_booked: 0, failed: 0, status_breakdown: {} }));
    renderApp(<InsightsView />, { withAuth: false });
    expect(await screen.findByText('Nothing to measure yet')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Plan a trip' })).toHaveAttribute('href', '/');
  });

  it('reads the previous server’s response as the empty state, not a broken page', async () => {
    serve(OLD_SHAPE_SUMMARY);
    renderApp(<InsightsView />, { withAuth: false });
    expect(await screen.findByText('Nothing to measure yet')).toBeInTheDocument();
    expect(screen.queryByText(/9,897/)).not.toBeInTheDocument();
  });

  it('shows an error with retry', async () => {
    let calls = 0;
    server.use(
      http.get('/api/analytics/summary', () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: 'nope' }, { status: 500 })
          : HttpResponse.json(travelSummary());
      }),
    );
    renderApp(<InsightsView />, { withAuth: false });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByRole('list', { name: /key figures/i })).toBeInTheDocument();
  });
});

describe('useChartTheme', () => {
  it('reads the CSS variables and reads them again when the theme changes', async () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'dark');
    root.style.setProperty('--brand', '255 138 91');
    const { result } = renderHook(() => useChartTheme());
    expect(result.current.color('brand')).toBe('rgb(255 138 91)');
    expect(result.current.color('brand', 0.4)).toBe('rgb(255 138 91 / 0.4)');

    act(() => {
      root.style.setProperty('--brand', '194 65 12');
      root.setAttribute('data-theme', 'light');
    });
    await waitFor(() => expect(result.current.color('brand')).toBe('rgb(194 65 12)'));

    root.style.removeProperty('--brand');
    root.removeAttribute('data-theme');
  });

  it('falls back to the dark palette when a variable cannot be read', () => {
    const { result } = renderHook(() => useChartTheme());
    expect(result.current.color('teal')).toMatch(/^rgb\(\d+ \d+ \d+\)$/);
  });
});
