import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router-dom';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '@/api/client';
import type { Workflow } from '@/api/types';
import { renderApp } from '@/test/utils';
import { server } from '@/test/server';
import { toast } from '@/ui';

import { TripsView } from './TripsView';

// Radix menus and selects probe pointer capture, which jsdom lacks.
beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.setPointerCapture ??= () => {};
});

const route = (id: string, from: string, to: string, over: Partial<Workflow> = {}): Workflow => ({
  workflow_id: id,
  user_request: `Plan a trip from ${from} to ${to}, departing 2026-12-20 and returning 2026-12-24, for 2 travellers with a total budget of INR 60000. Interests: beaches, food.`,
  goal: null,
  status: 'completed',
  plan: null,
  final_answer: null,
  warnings: [],
  totals: {},
  created_at: '2026-11-15T10:00:00Z',
  finished_at: '2026-11-15T10:01:00Z',
  ...over,
});

const GOA = route('wf-goa', 'Delhi', 'Goa');
const JAIPUR = route('wf-jaipur', 'Mumbai', 'Jaipur', {
  status: 'completed_with_warnings',
  warnings: ['Task 2: no flights found'],
  created_at: '2026-11-14T10:00:00Z',
});
const KOCHI = route('wf-kochi', 'Pune', 'Kochi', { status: 'failed', created_at: '2026-11-13T10:00:00Z' });

function listing(items: Workflow[], total = items.length) {
  return http.get('/api/workflows', ({ request }) => {
    const url = new URL(request.url);
    return HttpResponse.json({
      items,
      total,
      limit: Number(url.searchParams.get('limit')),
      skip: Number(url.searchParams.get('skip')),
    });
  });
}

function renderTrips(initial = '/trips') {
  return renderApp(
    <Routes>
      <Route path="/trips" element={<TripsView />} />
      <Route path="/trips/:id" element={<p>Trip page opened</p>} />
      <Route path="/" element={<p>Plan page</p>} />
    </Routes>,
    { route: initial },
  );
}

afterEach(() => {
  setAccessToken(null);
  vi.unstubAllGlobals();
});

describe('TripsView states', () => {
  it('shows a skeleton grid while loading, then the trip cards', async () => {
    server.use(listing([GOA, JAIPUR, KOCHI]));
    renderTrips();

    expect(screen.getByRole('status', { name: /loading your trips/i })).toBeInTheDocument();
    const cards = await screen.findAllByTestId('trip-card');
    expect(cards).toHaveLength(3);
    expect(screen.queryByRole('status', { name: /loading your trips/i })).not.toBeInTheDocument();
  });

  it('draws the route, dates, budget, status and links each card to its trip', async () => {
    server.use(listing([GOA, JAIPUR]));
    renderTrips();

    const goa = (await screen.findAllByTestId('trip-card'))[0];
    expect(within(goa).getByRole('link', { name: 'Delhi to Goa' })).toHaveAttribute('href', '/trips/wf-goa');
    expect(within(goa).getByText('20 Dec to 24 Dec')).toBeInTheDocument();
    expect(within(goa).getByText('4 nights')).toBeInTheDocument();
    expect(within(goa).getByText('2 travellers')).toBeInTheDocument();
    expect(within(goa).getByText(/60,000/)).toBeInTheDocument();
    expect(within(goa).getByText('Completed')).toBeInTheDocument();

    const jaipur = screen.getAllByTestId('trip-card')[1];
    expect(within(jaipur).getByText('Completed with warnings')).toBeInTheDocument();
    expect(within(jaipur).getByText('1 note')).toBeInTheDocument();
  });

  it('offers a Plan a trip action when there are no trips at all', async () => {
    server.use(listing([]));
    renderTrips();

    expect(await screen.findByText('No trips yet')).toBeInTheDocument();
    const action = screen.getByRole('link', { name: 'Plan a trip' });
    expect(action).toHaveAttribute('href', '/');
  });

  it('shows a friendly error with a working retry', async () => {
    let calls = 0;
    server.use(
      http.get('/api/workflows', () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: 'database is having a moment' }, { status: 500 })
          : HttpResponse.json({ items: [GOA], total: 1, limit: 12, skip: 0 });
      }),
    );
    renderTrips();

    expect(await screen.findByRole('alert')).toHaveTextContent(/something broke on our side/i);
    await userEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findAllByTestId('trip-card')).toHaveLength(1);
  });
});

describe('filters, search and sort', () => {
  it('asks the server for one status when a single-status chip is chosen', async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get('/api/workflows', ({ request }) => {
        seen.push(new URL(request.url).searchParams.get('status'));
        return HttpResponse.json({ items: [KOCHI], total: 1, limit: 12, skip: 0 });
      }),
    );
    renderTrips();
    await screen.findAllByTestId('trip-card');

    await userEvent.click(screen.getByRole('button', { name: 'Failed' }));
    await waitFor(() => expect(seen).toContain('failed'));
    expect(screen.getByRole('button', { name: 'Failed' })).toHaveAttribute('aria-pressed', 'true');

    await userEvent.click(screen.getByRole('button', { name: 'Completed' }));
    await waitFor(() => expect(seen).toContain('completed'));
  });

  it('"Needs attention" merges warnings and errors, newest first', async () => {
    const seen: (string | null)[] = [];
    const errored = route('wf-err', 'Delhi', 'Agra', {
      status: 'completed_with_errors',
      created_at: '2026-11-15T12:00:00Z',
    });
    server.use(
      http.get('/api/workflows', ({ request }) => {
        const status = new URL(request.url).searchParams.get('status');
        seen.push(status);
        if (status === 'completed_with_warnings') return HttpResponse.json({ items: [JAIPUR], total: 1, limit: 100, skip: 0 });
        if (status === 'completed_with_errors') return HttpResponse.json({ items: [errored], total: 1, limit: 100, skip: 0 });
        return HttpResponse.json({ items: [GOA], total: 1, limit: 12, skip: 0 });
      }),
    );
    renderTrips();
    await screen.findAllByTestId('trip-card');

    await userEvent.click(screen.getByRole('button', { name: 'Needs attention' }));
    await waitFor(() => {
      const links = screen.getAllByRole('link').map((l) => l.getAttribute('href'));
      expect(links.filter((h) => h?.startsWith('/trips/'))).toEqual(['/trips/wf-err', '/trips/wf-jaipur']);
    });
    expect(seen).toEqual(expect.arrayContaining(['completed_with_warnings', 'completed_with_errors']));
  });

  it('searches the loaded page and says so', async () => {
    server.use(listing([GOA, JAIPUR, KOCHI]));
    renderTrips();
    await screen.findAllByTestId('trip-card');
    expect(screen.getByText(/search and sort work on the trips loaded on this page/i)).toBeInTheDocument();

    await userEvent.type(screen.getByRole('searchbox', { name: /search trips/i }), 'jaipur');
    expect(screen.getAllByTestId('trip-card')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Mumbai to Jaipur' })).toBeInTheDocument();

    await userEvent.clear(screen.getByRole('searchbox', { name: /search trips/i }));
    await userEvent.type(screen.getByRole('searchbox', { name: /search trips/i }), 'zzzz');
    expect(await screen.findByText(/no trip on this page matches/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Clear search' }));
    expect(await screen.findAllByTestId('trip-card')).toHaveLength(3);
  });

  it('sorts the page by budget or destination', async () => {
    const rich = route('wf-rich', 'Delhi', 'Agra');
    rich.user_request = rich.user_request.replace('INR 60000', 'INR 250000');
    server.use(listing([GOA, rich, KOCHI]));
    renderTrips();
    await screen.findAllByTestId('trip-card');

    await userEvent.click(screen.getByRole('combobox', { name: /sort trips/i }));
    await userEvent.click(await screen.findByRole('option', { name: /budget, high to low/i }));
    await waitFor(() => {
      const first = screen.getAllByTestId('trip-card')[0];
      expect(within(first).getByRole('link')).toHaveTextContent('Delhi to Agra');
    });
  });
});

describe('pagination', () => {
  it('pages through the history with limit and skip', async () => {
    const requests: { limit: string | null; skip: string | null }[] = [];
    const twelve = Array.from({ length: 12 }, (_, i) => route(`wf-${i}`, 'Delhi', 'Goa'));
    server.use(
      http.get('/api/workflows', ({ request }) => {
        const p = new URL(request.url).searchParams;
        requests.push({ limit: p.get('limit'), skip: p.get('skip') });
        return HttpResponse.json({ items: twelve, total: 30, limit: 12, skip: Number(p.get('skip')) });
      }),
    );
    renderTrips();
    await screen.findAllByTestId('trip-card');

    expect(screen.getByText(/page/i, { selector: 'nav p' })).toHaveTextContent('Page 1 of 3');
    expect(screen.getByRole('button', { name: /previous/i })).toBeDisabled();
    expect(requests[0]).toEqual({ limit: '12', skip: '0' });

    await userEvent.click(screen.getByRole('button', { name: /next/i }));
    await waitFor(() => expect(requests).toContainEqual({ limit: '12', skip: '12' }));
    await waitFor(() => expect(screen.getByText(/page/i, { selector: 'nav p' })).toHaveTextContent('Page 2 of 3'));

    await userEvent.click(screen.getByRole('button', { name: /previous/i }));
    await waitFor(() => expect(screen.getByText(/page/i, { selector: 'nav p' })).toHaveTextContent('Page 1 of 3'));
  });

  it('shows no pagination for a single page', async () => {
    server.use(listing([GOA]));
    renderTrips();
    await screen.findAllByTestId('trip-card');
    expect(screen.queryByRole('navigation', { name: /pagination/i })).not.toBeInTheDocument();
  });
});

describe('card actions', () => {
  it('reruns a trip and opens the new one', async () => {
    let rerunOf = '';
    server.use(
      listing([GOA]),
      http.post('/api/workflows/:id/rerun', ({ params }) => {
        rerunOf = String(params.id);
        return HttpResponse.json({ workflow_id: 'wf-again', status: 'pending', rerun_of: rerunOf }, { status: 201 });
      }),
    );
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderTrips();
    await screen.findAllByTestId('trip-card');

    await userEvent.click(screen.getByRole('button', { name: /actions for delhi to goa/i }));
    await userEvent.click(await screen.findByRole('menuitem', { name: /rerun this trip/i }));

    expect(await screen.findByText('Trip page opened')).toBeInTheDocument();
    expect(rerunOf).toBe('wf-goa');
    expect(success).toHaveBeenCalledWith('Planning your trip again', expect.anything());
  });

  it('tells the person when a rerun fails and stays on the page', async () => {
    server.use(
      listing([GOA]),
      http.post('/api/workflows/:id/rerun', () => HttpResponse.json({ detail: 'Too many trips in progress' }, { status: 429 })),
    );
    const failure = vi.spyOn(toast, 'error').mockImplementation(() => 'id');
    renderTrips();
    await screen.findAllByTestId('trip-card');

    await userEvent.click(screen.getByRole('button', { name: /actions for delhi to goa/i }));
    await userEvent.click(await screen.findByRole('menuitem', { name: /rerun this trip/i }));

    await waitFor(() =>
      expect(failure).toHaveBeenCalledWith('Could not start the rerun', {
        description: 'Too many trips in progress',
      }),
    );
    expect(screen.queryByText('Trip page opened')).not.toBeInTheDocument();
  });

  it('downloads the PDF with an authenticated fetch', async () => {
    server.use(listing([GOA]));
    setAccessToken('bearer-abc');
    const fetchSpy = vi.fn().mockResolvedValue(new Response('PDF', { status: 200 }));
    vi.stubGlobal('fetch', fetchSpy);
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const success = vi.spyOn(toast, 'success').mockImplementation(() => 'id');
    renderTrips();
    await screen.findAllByTestId('trip-card');

    // Keep the session's own token for the download call.
    setAccessToken('bearer-abc');
    await userEvent.click(screen.getByRole('button', { name: /actions for delhi to goa/i }));
    await userEvent.click(await screen.findByRole('menuitem', { name: /download pdf/i }));

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/api\/workflows\/wf-goa\/report\.pdf$/);
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer bearer-abc');
    await waitFor(() => expect(success).toHaveBeenCalledWith('Report downloaded', expect.anything()));
  });

  it('disables Rerun and Download for a trip that is still running', async () => {
    server.use(listing([route('wf-run', 'Delhi', 'Goa', { status: 'running', finished_at: null })]));
    renderTrips();
    await screen.findAllByTestId('trip-card');

    await userEvent.click(screen.getByRole('button', { name: /actions for delhi to goa/i }));
    expect(await screen.findByRole('menuitem', { name: /rerun this trip/i })).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('menuitem', { name: /download pdf/i })).toHaveAttribute('aria-disabled', 'true');
  });
});

describe('TripsView: not booked yet, and the style', () => {
  it('shows "Not booked yet" for a plan nobody has booked, and the usual badge for one that was', async () => {
    server.use(
      listing([
        { ...GOA, booking_status: 'pending', style: 'balanced' },
        { ...JAIPUR, status: 'completed', booking_status: 'booked', style: 'luxury' },
      ]),
    );
    renderTrips();
    const [goa, jaipur] = await screen.findAllByTestId('trip-card');
    expect(within(goa).getByText('Not booked yet')).toBeInTheDocument();
    expect(within(goa).queryByText('Completed')).not.toBeInTheDocument();
    expect(within(jaipur).getByText('Completed')).toBeInTheDocument();
    expect(within(jaipur).queryByText('Not booked yet')).not.toBeInTheDocument();
  });

  it('marks each card with its travel style', async () => {
    server.use(
      listing([
        { ...GOA, style: 'cheapest' },
        { ...JAIPUR, style: 'luxury' },
        { ...KOCHI, style: 'balanced' },
      ]),
    );
    renderTrips();
    const cards = await screen.findAllByTestId('trip-card');
    expect(within(cards[0]).getByTestId('trip-style')).toHaveTextContent('Cheapest');
    expect(within(cards[1]).getByTestId('trip-style')).toHaveTextContent('Luxury');
    expect(within(cards[2]).getByTestId('trip-style')).toHaveTextContent('Budget-friendly');
  });

  it('a request typed in your own words, with no style on record, shows none', async () => {
    server.use(listing([{ ...GOA, user_request: 'A long weekend in Goa', goal: 'Goa weekend' }]));
    renderTrips();
    const [card] = await screen.findAllByTestId('trip-card');
    expect(within(card).queryByTestId('trip-style')).not.toBeInTheDocument();
  });
});
