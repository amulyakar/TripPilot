import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import { Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';

import { addDaysISO, todayISO } from '@/api/travel';
import { POPULAR_CITIES } from '@/lib/destinations';
import { formatDate } from '@/lib/format';
import PlanPage from '@/pages/PlanPage';
import { server, WORKFLOW } from '@/test/server';
import { TRIP_REQUEST } from '@/test/trip';
import { renderApp } from '@/test/utils';

function Trip() {
  const { pathname } = useLocation();
  return <p>Trip page at {pathname}</p>;
}

function renderPlan(route = '/') {
  return renderApp(
    <Routes>
      <Route path="/" element={<PlanPage />} />
      <Route path="/trips/:id" element={<Trip />} />
    </Routes>,
    { route },
  );
}

// The destinations endpoint is not live yet: these tests run on the curated fallback.
// (PlanPage.destinations.test.tsx covers the live endpoint.)
beforeEach(() => {
  server.use(http.get('/api/destinations', () => HttpResponse.json({ detail: 'Not Found' }, { status: 404 })));
});

/** The wrapper `data-plan-field` marks around each composer field. */
const field = (name: string) => document.querySelector<HTMLElement>(`[data-plan-field="${name}"]`)!;
const fromBox = () => document.getElementById('plan-from') as HTMLInputElement;
const toBox = () => document.getElementById('plan-to') as HTMLInputElement;
const planButton = () => document.querySelector<HTMLButtonElement>('form#composer button[type="submit"]')!;
const tryButton = () => screen.getByText('Try Delhi to Goa').closest('button') as HTMLButtonElement;

const FROM = addDaysISO(todayISO(), 21);
const TO = addDaysISO(FROM, 4);
const SENTENCE =
  `Plan a trip from Delhi to Goa, departing ${FROM} and returning ${TO}, ` +
  'for 2 travellers with a total budget of INR 60000. Interests: beaches, food. Style: budget-friendly.';

/** Record what the page posts to /api/workflows. */
function captureCreate(response: () => Response | Promise<Response> = () =>
  HttpResponse.json({ workflow_id: 'wf-new', status: 'pending' }, { status: 201 })) {
  const bodies: unknown[] = [];
  server.use(
    http.post('/api/workflows', async ({ request }) => {
      bodies.push(await request.json());
      return response();
    }),
  );
  return bodies;
}

describe('the hero', () => {
  it('greets the signed-in user by first name', async () => {
    renderPlan();
    // Waits on the DOM directly: role queries with names are slow on a page this size.
    await waitFor(() => expect(document.querySelector('h1')).toHaveTextContent('Where to next, Demo?'), {
      timeout: 4000,
    });
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
    expect(screen.getByText('Say where. We handle the rest.')).toBeInTheDocument();
  });
});

describe('validation', () => {
  it('stays quiet while someone types, then says what is missing once a field is left', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(fromBox());
    await user.keyboard('D');
    expect(screen.queryByText('Where are you leaving from?')).not.toBeInTheDocument();

    await user.clear(fromBox());
    await user.tab();
    expect(await screen.findByText('Where are you leaving from?')).toBeInTheDocument();
  });

  it('tells you kindly when both ends are the same city', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.type(fromBox(), 'Goa');
    await user.keyboard('{Escape}');
    await user.type(toBox(), 'goa');
    await user.tab();

    expect(await screen.findByText(/that is where you are leaving from/i)).toBeInTheDocument();
  });

  it('pressing Plan my trip on an empty form lists what is missing, moves focus to the first gap and sends nothing', async () => {
    const user = userEvent.setup();
    const bodies = captureCreate();
    renderPlan();

    await user.click(planButton());

    expect(await screen.findByText('Where are you leaving from?')).toBeInTheDocument();
    expect(screen.getByText('Where would you like to go?')).toBeInTheDocument();
    expect(screen.getByText('Choose your travel dates.')).toBeInTheDocument();
    expect(screen.getByText(/add a total budget/i)).toBeInTheDocument();
    expect(fromBox()).toHaveFocus();
    expect(fromBox()).toHaveAttribute('aria-invalid', 'true');
    // Focus alone must not spring the suggestion list open over the other messages.
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });
});

describe('"Try Delhi to Goa"', () => {
  it('fills every field: three weeks out, four nights, two travellers, INR 60,000, beaches and food', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(tryButton());

    expect(fromBox()).toHaveValue('Delhi');
    expect(toBox()).toHaveValue('Goa');
    expect(within(field('dates')).getByRole('button')).toHaveTextContent(
      `${formatDate(FROM)} to ${formatDate(TO)}, 4 nights`,
    );
    expect(within(field('travellers')).getByRole('button')).toHaveTextContent('2 travellers');
    expect(screen.getByLabelText('Total budget')).toHaveValue('60,000');
    expect(screen.getByRole('button', { name: 'Beaches', pressed: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Food', pressed: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'History', pressed: false })).toBeInTheDocument();
    expect(screen.getByText('about INR 12,000 a day')).toBeInTheDocument();
  });

  it('can be applied from a link: /?prefill=delhi-goa', async () => {
    renderPlan('/?prefill=delhi-goa');
    await waitFor(() => expect(toBox()).toHaveValue('Goa'));
    expect(fromBox()).toHaveValue('Delhi');
  });

  it('fills everything for the given route from the command palette link: /?from=Mumbai&to=Goa&try=1', async () => {
    renderPlan('/?from=Mumbai&to=Goa&try=1');
    await waitFor(() => expect(toBox()).toHaveValue('Goa'));
    expect(fromBox()).toHaveValue('Mumbai');
    expect(screen.getByLabelText('Total budget')).toHaveValue('60,000');
    expect(within(field('dates')).getByRole('button')).toHaveTextContent('4 nights');
    expect(within(field('travellers')).getByRole('button')).toHaveTextContent('2 travellers');
  });

  it('can fill just the cities from a link: /?from=Mumbai&to=Goa', async () => {
    renderPlan('/?from=Mumbai&to=Goa');
    await waitFor(() => expect(fromBox()).toHaveValue('Mumbai'));
    expect(toBox()).toHaveValue('Goa');
    expect(screen.getByLabelText('Total budget')).toHaveValue('');
  });
});

describe('budget', () => {
  it('groups thousands as you type and keeps the per-day hint live', async () => {
    const user = userEvent.setup();
    renderPlan();
    await user.click(tryButton());

    const budget = screen.getByLabelText('Total budget');
    await user.clear(budget);
    await user.type(budget, '45000');
    expect(budget).toHaveValue('45,000');
    expect(screen.getByText('about INR 9,000 a day')).toBeInTheDocument();

    await user.type(budget, '0');
    expect(budget).toHaveValue('4,50,000');
  });

  it('ignores anything that is not a digit', async () => {
    const user = userEvent.setup();
    renderPlan();
    const budget = screen.getByLabelText('Total budget');
    await user.type(budget, 'rs 12ab');
    expect(budget).toHaveValue('12');
  });
});

describe('the travellers popover', () => {
  it('steps from 1 to 9 and reads back in words', async () => {
    const user = userEvent.setup();
    renderPlan();

    const trigger = within(field('travellers')).getByRole('button');
    expect(trigger).toHaveTextContent('2 travellers');
    await user.click(trigger);

    await user.click(await screen.findByRole('button', { name: 'Decrease travellers' }));
    expect(trigger).toHaveTextContent('1 traveller');
    expect(screen.getByRole('button', { name: 'Decrease travellers' })).toBeDisabled();

    const spin = screen.getByRole('spinbutton', { name: 'Travellers' });
    spin.focus();
    await user.keyboard('{End}');
    expect(trigger).toHaveTextContent('9 travellers');
    expect(screen.getByRole('button', { name: 'Increase travellers' })).toBeDisabled();
  });
});

describe('the city comboboxes', () => {
  it('suggests cities as you type and shows what each one is known for', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(toBox());
    await user.keyboard('go');

    const list = await screen.findByRole('listbox', { name: 'Suggested cities' });
    const options = within(list).getAllByRole('option');
    expect(options[0]).toHaveTextContent('Goa');
    expect(options[0]).toHaveTextContent('India');
  });

  it('moves with the arrow keys, picks with Enter and does not submit the form', async () => {
    const user = userEvent.setup();
    const bodies = captureCreate();
    renderPlan();

    await user.click(toBox());
    await user.keyboard('{ArrowDown}');
    expect(toBox()).toHaveAttribute('aria-expanded', 'true');

    const options = screen.getAllByRole('option');
    expect(options[0]).toHaveAttribute('aria-selected', 'true');
    expect(toBox()).toHaveAttribute('aria-activedescendant', options[0].id);

    await user.keyboard('{ArrowDown}');
    expect(screen.getAllByRole('option')[1]).toHaveAttribute('aria-selected', 'true');

    // With nothing typed the list is the curated order, so the second row is the second city.
    await user.keyboard('{Enter}');
    expect(toBox()).toHaveValue(POPULAR_CITIES[1].city);
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(bodies).toHaveLength(0);
    // Picking a city is not the same as pressing "Plan my trip".
    expect(screen.queryByText('Where are you leaving from?')).not.toBeInTheDocument();
  });

  it('wraps around with ArrowUp and opens from the bottom', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(toBox());
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();

    await user.keyboard('{ArrowUp}');
    const options = screen.getAllByRole('option');
    expect(options[options.length - 1]).toHaveAttribute('aria-selected', 'true');
  });

  it('closes on Escape and keeps what was typed', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(toBox());
    await user.keyboard('del');
    expect(await screen.findByRole('listbox')).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(toBox()).toHaveValue('del');
    expect(toBox()).toHaveFocus();
  });

  it('lets you type a town that is not in the list', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(toBox());
    await user.keyboard('Hubballi');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    await user.tab();
    expect(toBox()).toHaveValue('Hubballi');
  });

  it('picks with the mouse too, and does not suggest the other end of the trip again', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.type(fromBox(), 'Delhi');
    await user.keyboard('{Escape}');
    await user.click(toBox());
    expect(within(await screen.findByRole('listbox')).queryByText('Delhi')).not.toBeInTheDocument();

    await user.click(screen.getByRole('option', { name: /Jaipur/ }));
    expect(toBox()).toHaveValue('Jaipur');
  });

  it('swaps the two cities', async () => {
    const user = userEvent.setup();
    renderPlan();
    await user.click(tryButton());

    await user.click(screen.getByRole('button', { name: 'Swap origin and destination' }));
    expect(fromBox()).toHaveValue('Goa');
    expect(toBox()).toHaveValue('Delhi');
  });
});

describe('interests', () => {
  it('toggles a chip on and off', async () => {
    const user = userEvent.setup();
    renderPlan();

    const nature = screen.getByRole('button', { name: 'Nature' });
    expect(nature).toHaveAttribute('aria-pressed', 'false');
    await user.click(nature);
    expect(nature).toHaveAttribute('aria-pressed', 'true');
    await user.click(nature);
    expect(nature).toHaveAttribute('aria-pressed', 'false');
  });
});

describe('submitting the form', () => {
  it('posts the exact sentence the backend reads, then opens the trip', async () => {
    const user = userEvent.setup();
    const bodies = captureCreate();
    renderPlan();

    await user.click(tryButton());
    await user.click(planButton());

    expect(await screen.findByText('Trip page at /trips/wf-new')).toBeInTheDocument();
    expect(bodies).toEqual([{ user_request: SENTENCE }]);
  });

  it('leaves the interests sentence out when none are chosen, and says "1 traveller"', async () => {
    const user = userEvent.setup();
    const bodies = captureCreate();
    renderPlan();

    await user.click(tryButton());
    await user.click(screen.getByRole('button', { name: 'Beaches', pressed: true }));
    await user.click(screen.getByRole('button', { name: 'Food', pressed: true }));
    await user.click(within(field('travellers')).getByRole('button'));
    await user.click(await screen.findByRole('button', { name: 'Decrease travellers' }));
    await user.keyboard('{Escape}');
    await user.click(planButton());

    await screen.findByText('Trip page at /trips/wf-new');
    expect(bodies).toEqual([
      {
        user_request:
          `Plan a trip from Delhi to Goa, departing ${FROM} and returning ${TO}, ` +
          'for 1 traveller with a total budget of INR 60000. Style: budget-friendly.',
      },
    ]);
  });

  it('shows a loading state on the button and locks the fields while the request is out', async () => {
    const user = userEvent.setup();
    // The response is held until the test lets it go, so the assertions never race it.
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    captureCreate(async () => {
      await gate;
      return HttpResponse.json({ workflow_id: 'wf-slow', status: 'pending' }, { status: 201 });
    });
    renderPlan();

    await user.click(tryButton());
    await user.click(planButton());

    await waitFor(() => expect(planButton()).toHaveAttribute('aria-busy', 'true'));
    expect(planButton()).toHaveTextContent('Starting your trip');
    expect(planButton()).toBeDisabled();
    expect(fromBox()).toBeDisabled();

    release();
    expect(await screen.findByText('Trip page at /trips/wf-slow')).toBeInTheDocument();
  });

  it("shows the guard's 400 message inline in a calm callout and stays on the page", async () => {
    const user = userEvent.setup();
    const blocked =
      'This request was blocked because it looks like a prompt-injection attempt. Rephrase it as a plain goal.';
    captureCreate(() => HttpResponse.json({ detail: blocked }, { status: 400 }));
    renderPlan();

    await user.click(tryButton());
    await user.click(planButton());

    const callout = await screen.findByRole('alert');
    expect(callout).toHaveTextContent('We could not start this trip');
    expect(callout).toHaveTextContent(blocked);
    expect(screen.queryByText(/Trip page at/)).not.toBeInTheDocument();
    // The form is usable again, with what was entered still there.
    expect(planButton()).toBeEnabled();
    expect(toBox()).toHaveValue('Goa');

    // Editing clears the message: the next attempt starts clean.
    await user.type(toBox(), 'x');
    await waitFor(() => expect(screen.queryByText(blocked)).not.toBeInTheDocument());
  });

  it('explains a dead backend in words', async () => {
    const user = userEvent.setup();
    server.use(http.post('/api/workflows', () => HttpResponse.error()));
    renderPlan();

    await user.click(tryButton());
    await user.click(planButton());

    expect(await screen.findByRole('alert')).toHaveTextContent(/cannot reach the server/i);
  });
});

describe('travel style', () => {
  const styleRadio = (name: string) => screen.getByRole('radio', { name });

  it('sits right after the budget, with Budget-friendly chosen to begin with', () => {
    renderPlan();
    const group = screen.getByRole('radiogroup', { name: 'Travel style' });
    expect(styleRadio('Budget-friendly')).toBeChecked();
    // The order of the form: the budget field, then the style, then the interests.
    const budget = field('budget');
    const style = field('style');
    const interests = screen.getByRole('group', { name: 'Interests' });
    expect(budget.compareDocumentPosition(style) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(style.compareDocumentPosition(interests) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(style).toContainElement(group);
  });

  it.each([
    ['Cheapest', 'cheapest'],
    ['Budget-friendly', 'budget-friendly'],
    ['Luxury', 'luxury'],
  ])('choosing %s sends "Style: %s." as the last sentence', async (label, word) => {
    const user = userEvent.setup();
    const bodies = captureCreate();
    renderPlan();

    await user.click(tryButton());
    await user.click(screen.getByText(label, { selector: 'span' }));
    expect(styleRadio(label)).toBeChecked();
    await user.click(planButton());

    await screen.findByText('Trip page at /trips/wf-new');
    expect(bodies).toEqual([
      {
        user_request:
          `Plan a trip from Delhi to Goa, departing ${FROM} and returning ${TO}, ` +
          `for 2 travellers with a total budget of INR 60000. Interests: beaches, food. Style: ${word}.`,
      },
    ]);
  });

  it('is kept when "Try Delhi to Goa" fills the rest', async () => {
    const user = userEvent.setup();
    renderPlan();
    await user.click(screen.getByText('Luxury', { selector: 'span' }));
    await user.click(tryButton());
    expect(styleRadio('Luxury')).toBeChecked();
    expect(fromBox()).toHaveValue('Delhi');
  });

  it('is locked with the other fields while the request is out', async () => {
    const user = userEvent.setup();
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    captureCreate(async () => {
      await gate;
      return HttpResponse.json({ workflow_id: 'wf-slow', status: 'pending' }, { status: 201 });
    });
    renderPlan();
    await user.click(tryButton());
    await user.click(planButton());
    await waitFor(() => expect(styleRadio('Luxury')).toBeDisabled());
    release();
    await screen.findByText('Trip page at /trips/wf-slow');
  });

  it('is not part of the free-text request (what you write is sent as written)', async () => {
    const user = userEvent.setup();
    renderPlan();
    await user.click(screen.getByRole('button', { name: 'Describe it in your own words' }));
    expect(screen.queryByRole('radiogroup', { name: 'Travel style' })).not.toBeInTheDocument();
  });
});

describe('describe it in your own words', () => {
  async function openTextMode() {
    const user = userEvent.setup();
    renderPlan();
    await user.click(screen.getByRole('button', { name: 'Describe it in your own words' }));
    return { user, box: screen.getByRole('textbox', { name: 'Describe your trip' }) };
  }

  it('swaps the fields for a textarea, a counter and a calm note, and back again', async () => {
    const { user, box } = await openTextMode();

    expect(screen.queryByRole('combobox', { name: 'From' })).not.toBeInTheDocument();
    expect(screen.getByText('0 / 8,000')).toBeInTheDocument();
    expect(within(screen.getByRole('form', { name: 'Plan a trip' })).getByText(/no money moves/i)).toBeInTheDocument();

    await user.click(box);
    await user.paste('Jaipur in March');
    expect(screen.getByText('15 / 8,000')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Use the trip form' }));
    expect(fromBox()).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Describe it in your own words' }));
    expect(screen.getByRole('textbox', { name: 'Describe your trip' })).toHaveValue('Jaipur in March');
  });

  it('sends the words as written, trimmed', async () => {
    const bodies = captureCreate();
    const { user, box } = await openTextMode();

    await user.click(box);
    await user.paste('  A weekend in Jaipur from Mumbai, 40,000 rupees, 12 to 15 December, two of us.  ');
    await user.click(planButton());

    await screen.findByText('Trip page at /trips/wf-new');
    expect(bodies).toEqual([
      { user_request: 'A weekend in Jaipur from Mumbai, 40,000 rupees, 12 to 15 December, two of us.' },
    ]);
  });

  it('asks for something when it is empty', async () => {
    const bodies = captureCreate();
    const { user, box } = await openTextMode();

    await user.click(planButton());
    expect(await screen.findByText(/tell us where you want to go/i)).toBeInTheDocument();
    expect(box).toHaveFocus();
    expect(bodies).toHaveLength(0);
  });

  it('counts past 8,000 without stopping you, and holds the request back with a clear reason', async () => {
    const bodies = captureCreate();
    const { user, box } = await openTextMode();

    await user.click(box);
    await user.paste('x'.repeat(8001));
    expect(screen.getByText('8,001 / 8,000')).toBeInTheDocument();

    await user.click(planButton());
    expect(await screen.findByText(/over 8,000 characters/i)).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });

  it('shows the guard message here too', async () => {
    captureCreate(() => HttpResponse.json({ detail: 'The request must be under 8000 characters.' }, { status: 400 }));
    const { user, box } = await openTextMode();

    await user.click(box);
    await user.paste('A trip');
    await user.click(planButton());
    expect(await screen.findByRole('alert')).toHaveTextContent('The request must be under 8000 characters.');
  });
});

describe('popular routes', () => {
  it('fills the cities and suggests interests, leaving the rest alone', async () => {
    const user = userEvent.setup();
    renderPlan();

    await user.click(screen.getByRole('button', { name: 'Plan a trip from Mumbai to Bengaluru' }));

    expect(fromBox()).toHaveValue('Mumbai');
    expect(toBox()).toHaveValue('Bengaluru');
    expect(screen.getByRole('button', { name: 'Food', pressed: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Nature', pressed: true })).toBeInTheDocument();
    expect(screen.getByLabelText('Total budget')).toHaveValue('');
  });

  it('offers the four routes from the brief', () => {
    renderPlan();
    const section = screen.getByRole('region', { name: 'Popular routes' });
    expect(within(section).getAllByRole('button').map((b) => b.getAttribute('aria-label'))).toEqual([
      'Plan a trip from Delhi to Goa',
      'Plan a trip from Mumbai to Bengaluru',
      'Plan a trip from Delhi to Jaipur',
      'Plan a trip from Mumbai to Goa',
    ]);
  });
});

describe('recent trips', () => {
  const recent = () => screen.getByRole('region', { name: 'Your recent trips' });

  it('shows a skeleton while loading', async () => {
    server.use(
      http.get('/api/workflows', async () => {
        await delay(120);
        return HttpResponse.json({ items: [WORKFLOW], total: 1, limit: 4, skip: 0 });
      }),
    );
    renderPlan();
    expect(screen.getByRole('status', { name: 'Loading your recent trips' })).toBeInTheDocument();
    expect(await within(recent()).findByRole('link', { name: /Compare EV prices in India/ })).toBeInTheDocument();
    expect(screen.queryByRole('status', { name: 'Loading your recent trips' })).not.toBeInTheDocument();
  });

  it('lists a trip made with the form by route, dates, travellers, budget and status', async () => {
    server.use(
      http.get('/api/workflows', () =>
        HttpResponse.json({
          items: [
            { ...WORKFLOW, workflow_id: 'wf-a', user_request: TRIP_REQUEST, status: 'completed' },
            { ...WORKFLOW, workflow_id: 'wf-b', status: 'failed' },
            { ...WORKFLOW, workflow_id: 'wf-c', status: 'running' },
          ],
          total: 3,
          limit: 4,
          skip: 0,
        }),
      ),
    );
    renderPlan();

    const link = await within(recent()).findByRole('link', { name: /Delhi to Goa/ });
    expect(link).toHaveAttribute('href', '/trips/wf-a');
    expect(link).toHaveTextContent('20 to 24 Dec');
    expect(link).toHaveTextContent('2 travellers');
    expect(link).toHaveTextContent('Planned');

    const links = within(recent()).getAllByRole('link');
    expect(links.some((l) => l.textContent?.includes('Failed'))).toBe(true);
    expect(links.some((l) => l.textContent?.includes('Planning'))).toBe(true);
  });

  it('says "Not booked yet" for a plan nobody has booked', async () => {
    server.use(
      http.get('/api/workflows', () =>
        HttpResponse.json({
          items: [
            { ...WORKFLOW, workflow_id: 'wf-p', user_request: TRIP_REQUEST, status: 'completed', booking_status: 'pending' },
            { ...WORKFLOW, workflow_id: 'wf-b', user_request: TRIP_REQUEST, status: 'completed', booking_status: 'booked' },
          ],
          total: 2,
          limit: 4,
          skip: 0,
        }),
      ),
    );
    renderPlan();
    const pending = await within(recent()).findByRole('link', { name: /Not booked yet/ });
    expect(pending).toHaveAttribute('href', '/trips/wf-p');
    const links = within(recent()).getAllByRole('link');
    expect(links.find((l) => l.getAttribute('href') === '/trips/wf-b')).toHaveTextContent('Planned');
  });

  it('shows at most four', async () => {
    server.use(
      http.get('/api/workflows', () =>
        HttpResponse.json({
          items: Array.from({ length: 6 }, (_, i) => ({ ...WORKFLOW, workflow_id: `wf-${i}` })),
          total: 6,
          limit: 4,
          skip: 0,
        }),
      ),
    );
    renderPlan();
    await within(recent()).findAllByRole('link', { name: /Compare EV prices/ });
    expect(within(recent()).getAllByRole('link', { name: /Compare EV prices/ })).toHaveLength(4);
  });

  it('has a designed empty state whose action fills the example', async () => {
    const user = userEvent.setup();
    server.use(http.get('/api/workflows', () => HttpResponse.json({ items: [], total: 0, limit: 4, skip: 0 })));
    renderPlan();

    expect(await within(recent()).findByText('No trips yet')).toBeInTheDocument();
    await user.click(within(recent()).getByRole('button', { name: 'Try Delhi to Goa' }));
    expect(toBox()).toHaveValue('Goa');
  });

  it('has an error state with a retry that works', async () => {
    const user = userEvent.setup();
    let calls = 0;
    server.use(
      http.get('/api/workflows', () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: 'boom' }, { status: 500 })
          : HttpResponse.json({ items: [WORKFLOW], total: 1, limit: 4, skip: 0 });
      }),
    );
    renderPlan();

    expect(await within(recent()).findByText('Something broke on our side')).toBeInTheDocument();
    await user.click(within(recent()).getByRole('button', { name: 'Try again' }));
    expect(await within(recent()).findByRole('link', { name: /Compare EV prices in India/ })).toBeInTheDocument();
  });
});

describe('below the fold', () => {
  it('explains how it works in three steps and states the three promises', () => {
    renderPlan();

    const steps = within(screen.getByRole('region', { name: 'How it works' })).getAllByRole('listitem');
    expect(steps).toHaveLength(3);

    expect(screen.getByText('Test bookings, no money moves')).toBeInTheDocument();
    expect(screen.getByText('Every price cited')).toBeInTheDocument();
    expect(screen.getByText('Checked by code')).toBeInTheDocument();
  });
});
