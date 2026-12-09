import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import { Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import PlanPage from '@/pages/PlanPage';
import { server, USER } from '@/test/server';
import { renderApp } from '@/test/utils';

import type { Destination } from './destinations';

function renderPlan() {
  return renderApp(
    <Routes>
      <Route path="/" element={<PlanPage />} />
    </Routes>,
  );
}

const fromBox = () => document.getElementById('plan-from') as HTMLInputElement;
const toBox = () => document.getElementById('plan-to') as HTMLInputElement;

// Role queries with names are slow on a page this size, so waits read the DOM directly.
const optionTexts = () => Array.from(document.querySelectorAll('[role="option"]')).map((o) => o.textContent ?? '');
const hasOption = (starts: string) =>
  waitFor(() => expect(optionTexts().some((text) => text.startsWith(starts))).toBe(true), { timeout: 3000 });
const heading = () => document.querySelector('h1');

function dest(name: string, over: Partial<Destination> = {}): Destination {
  return {
    slug: name.toLowerCase(),
    name,
    country: 'India',
    country_code: 'IN',
    iata_codes: [name.slice(0, 3).toUpperCase()],
    lat: 15,
    lon: 74,
    timezone: 'Asia/Kolkata',
    tags: [],
    popular: true,
    ...over,
  };
}

/** Serve `/api/destinations` from a function of the query, recording every call. */
function serveDestinations(answer: (q: string, limit: number) => Destination[] | Response) {
  const calls: { q: string; limit: number }[] = [];
  server.use(
    http.get('/api/destinations', ({ request }) => {
      const params = new URL(request.url).searchParams;
      const q = params.get('q') ?? '';
      const limit = Number(params.get('limit'));
      calls.push({ q, limit });
      const result = answer(q, limit);
      return result instanceof Response ? result : HttpResponse.json({ items: result });
    }),
  );
  return calls;
}

describe('city suggestions from /api/destinations', () => {
  it('shows what the server answers: the country and the airport code', async () => {
    const user = userEvent.setup();
    serveDestinations((q) =>
      q === 'go'
        ? [
            dest('Goa', { iata_codes: ['GOI'], tags: ['beach', 'food'] }),
            dest('Gokarna', { iata_codes: ['GOX'], tags: ['beach'] }),
          ]
        : [],
    );
    renderPlan();

    await user.click(toBox());
    await user.keyboard('go');

    // Gokarna is not in the curated list, so seeing it proves the server answered.
    await hasOption('Gokarna');
    const gokarna = optionTexts().find((text) => text.startsWith('Gokarna'));
    expect(gokarna).toContain('India');
    expect(gokarna).toContain('GOX');
    expect(gokarna).toContain('Beach');
  });

  it('is keyboard accessible with the server list, and picking sets the city', async () => {
    const user = userEvent.setup();
    serveDestinations(() => [dest('Gokarna', { iata_codes: ['GOX'] }), dest('Hampi', { iata_codes: ['BEP'] })]);
    renderPlan();

    await user.click(toBox());
    await hasOption('Hampi');

    await user.keyboard('{ArrowDown}{ArrowDown}{Enter}');
    expect(toBox()).toHaveValue('Hampi');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('waits for a pause in typing before asking: one request for "goa", not one per key', async () => {
    const user = userEvent.setup();
    const calls = serveDestinations(() => [dest('Goa')]);
    renderPlan();

    await user.click(toBox());
    await user.keyboard('goa');
    await waitFor(() => expect(calls.some((c) => c.q === 'goa')).toBe(true), { timeout: 3000 });

    const typed = calls.map((c) => c.q).filter((q) => q !== '');
    expect(typed).toEqual(['goa']);
    // The combobox asks for a few spare rows so excluding the other end still fills the list.
    expect(calls.find((c) => c.q === 'goa')?.limit).toBe(8);
  });

  it('does not suggest the city already chosen at the other end', async () => {
    const user = userEvent.setup();
    serveDestinations(() => [dest('Goa'), dest('Gokarna')]);
    renderPlan();

    await user.type(fromBox(), 'Goa');
    await user.keyboard('{Escape}');
    await user.click(toBox());

    await hasOption('Gokarna');
    expect(optionTexts().some((text) => text.startsWith('Goa') && !text.startsWith('Gokarna'))).toBe(false);
  });

  it('falls back to the curated list when the endpoint is not found, and stops asking', async () => {
    const user = userEvent.setup();
    const calls = serveDestinations(() => HttpResponse.json({ detail: 'Not Found' }, { status: 404 }));
    renderPlan();

    await user.click(toBox());
    await user.keyboard('go');
    await hasOption('Goa');

    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    const settled = calls.length;
    // More typing changes the query, but the endpoint is known to be missing: no further calls.
    await user.keyboard('{Backspace}');
    await delay(400);
    await hasOption('Goa');
    expect(calls.length).toBe(settled);
  });

  it('falls back when the endpoint errors out or returns nothing', async () => {
    const user = userEvent.setup();
    serveDestinations(() => HttpResponse.json({ detail: 'boom' }, { status: 500 }));
    const { unmount } = renderPlan();
    await user.click(toBox());
    await user.keyboard('del');
    await hasOption('Delhi');
    unmount();

    serveDestinations(() => []);
    renderPlan();
    await user.click(toBox());
    await user.keyboard('del');
    await delay(300);
    await hasOption('Delhi');
  });

  it('still lets you type a place nobody has heard of', async () => {
    const user = userEvent.setup();
    serveDestinations(() => []);
    renderPlan();

    await user.click(toBox());
    await user.keyboard('Hubballi');
    await delay(300);
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(toBox()).toHaveValue('Hubballi');
  });
});

describe('popular routes from /api/destinations', () => {
  const popular = [
    dest('Goa', { iata_codes: ['GOI'], tags: ['beach', 'food'] }),
    dest('Jaipur', { iata_codes: ['JAI'], tags: ['fort', 'shopping'] }),
    dest('Kochi', { iata_codes: ['COK'], tags: ['backwaters'] }),
    dest('Udaipur', { iata_codes: ['UDR'], tags: ['lake', 'palace'] }),
    dest('Agra', { iata_codes: ['AGR'], tags: ['heritage'] }),
  ];

  it('builds the four cards from the server’s popular destinations and prefills from them', async () => {
    const user = userEvent.setup();
    const calls = serveDestinations((q) => (q === '' ? popular : []));
    renderPlan();

    const section = screen.getByRole('region', { name: 'Popular routes' });
    await waitFor(() =>
      expect(within(section).getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual([
        'Plan a trip from Delhi to Goa',
        'Plan a trip from Mumbai to Jaipur',
        'Plan a trip from Delhi to Kochi',
        'Plan a trip from Mumbai to Udaipur',
      ]),
    );
    expect(calls.some((c) => c.q === '' && c.limit === 12)).toBe(true);

    await user.click(within(section).getByRole('button', { name: 'Plan a trip from Mumbai to Jaipur' }));
    expect(fromBox()).toHaveValue('Mumbai');
    expect(toBox()).toHaveValue('Jaipur');
    // Interests come from the destination's tags.
    expect(screen.getByRole('button', { name: 'History', pressed: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Shopping', pressed: true })).toBeInTheDocument();
  });

  it('keeps the curated four when the server has too few', async () => {
    serveDestinations(() => popular.slice(0, 2));
    renderPlan();
    await delay(200);
    const section = screen.getByRole('region', { name: 'Popular routes' });
    expect(within(section).getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual([
      'Plan a trip from Delhi to Goa',
      'Plan a trip from Mumbai to Bengaluru',
      'Plan a trip from Delhi to Jaipur',
      'Plan a trip from Mumbai to Goa',
    ]);
  });
});

describe('defaults from the profile', () => {
  const me = {
    ...USER,
    profile: { home: { city: 'Mumbai', iata: 'BOM', country_code: 'IN' }, phone: null },
    preferences: { currency: 'USD', interests: ['food', 'Nature'], default_travellers: 3, default_budget: 1500 },
  };

  it('prefills From, currency, interests, travellers and budget', async () => {
    server.use(
      http.get('/api/destinations', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })),
      http.get('/api/auth/me', () => HttpResponse.json(me)),
    );
    renderPlan();

    await waitFor(() => expect(fromBox()).toHaveValue('Mumbai'), { timeout: 4000 });
    expect(toBox()).toHaveValue('');
    expect(screen.getByRole('combobox', { name: 'Currency' })).toHaveTextContent('USD');
    expect(screen.getByLabelText('Total budget')).toHaveValue('1,500');
    expect(screen.getByText('For everyone, flights and hotel included')).toBeInTheDocument();
    expect(
      document.querySelector('[data-plan-field="travellers"] button'),
    ).toHaveTextContent('3 travellers');
    expect(screen.getByRole('button', { name: 'Food', pressed: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Nature', pressed: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Beaches', pressed: false })).toBeInTheDocument();
  });

  it('never overwrites what has already been typed, but still fills the rest', async () => {
    const user = userEvent.setup();
    server.use(
      http.get('/api/destinations', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })),
      http.get('/api/auth/me', async () => {
        await delay(250);
        return HttpResponse.json(me);
      }),
    );
    renderPlan();

    await user.type(fromBox(), 'Pune');
    await user.keyboard('{Escape}');

    await waitFor(() => expect(screen.getByLabelText('Total budget')).toHaveValue('1,500'), { timeout: 4000 });
    expect(fromBox()).toHaveValue('Pune');
  });

  it('is not overwritten by a link that sets the cities', async () => {
    server.use(
      http.get('/api/destinations', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })),
      http.get('/api/auth/me', () => HttpResponse.json(me)),
    );
    renderApp(
      <Routes>
        <Route path="/" element={<PlanPage />} />
      </Routes>,
      { route: '/?from=Delhi&to=Goa' },
    );

    await waitFor(() => expect(screen.getByLabelText('Total budget')).toHaveValue('1,500'), { timeout: 4000 });
    expect(fromBox()).toHaveValue('Delhi');
    expect(toBox()).toHaveValue('Goa');
  });

  it('ignores a profile that is missing or malformed', async () => {
    server.use(
      http.get('/api/destinations', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })),
      http.get('/api/auth/me', () =>
        HttpResponse.json({
          ...USER,
          profile: { home: { city: 42 } },
          preferences: { currency: 'XYZ', interests: 'food', default_travellers: 99, default_budget: -5 },
        }),
      ),
    );
    renderPlan();

    await waitFor(() => expect(heading()).toHaveTextContent('Where to next, Demo?'), { timeout: 4000 });
    await delay(200);
    expect(fromBox()).toHaveValue('');
    expect(screen.getByLabelText('Total budget')).toHaveValue('');
    expect(document.querySelector('[data-plan-field="travellers"] button')).toHaveTextContent('2 travellers');
    expect(screen.getByRole('combobox', { name: 'Currency' })).toHaveTextContent('INR');
  });

  it('starts routes from the home city', async () => {
    serveDestinations((q) => (q === '' ? [dest('Goa'), dest('Mumbai'), dest('Jaipur'), dest('Kochi'), dest('Agra')] : []));
    server.use(http.get('/api/auth/me', () => HttpResponse.json(me)));
    renderPlan();

    const section = screen.getByRole('region', { name: 'Popular routes' });
    await waitFor(
      () =>
        expect(within(section).getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual([
          'Plan a trip from Mumbai to Goa',
          'Plan a trip from Mumbai to Jaipur',
          'Plan a trip from Mumbai to Kochi',
          'Plan a trip from Mumbai to Agra',
        ]),
      { timeout: 4000 },
    );
  });
});

describe('copy', () => {
  it('never talks about AI, models, tokens or agents', async () => {
    server.use(http.get('/api/destinations', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })));
    const user = userEvent.setup();
    renderPlan();

    const words = /\b(AI|agents?|models?|tokens?|LLM|GPT)\b/i;
    expect(document.body.textContent).not.toMatch(words);

    await user.click(screen.getByRole('button', { name: 'Describe it in your own words' }));
    expect(document.body.textContent).not.toMatch(words);
  });
});
