import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { StreamEvent, WorkflowDetail } from '@/api/types';
import { server } from '@/test/server';
import { TRIP_WORKFLOW, tripTasks } from '@/test/trip';
import { renderApp } from '@/test/utils';
import { taskList } from '@/features/trip/live/testHelpers';

import TripPage from './TripPage';

// The event stream is a network feature of its own (tested in hooks/); here it is a store the test controls.
const stream = vi.hoisted(() => {
  const empty = {
    events: [] as unknown[],
    plan: null as unknown,
    tasks: {},
    totals: {},
    status: 'streaming' as string,
    finished: false,
    error: null as string | null,
    connected: false,
    taskList: [] as unknown[],
  };
  let value = empty;
  const listeners = new Set<() => void>();
  return {
    empty,
    get: () => value,
    set: (next: typeof empty) => {
      value = next;
      listeners.forEach((l) => l());
    },
    subscribe: (l: () => void) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
  };
});

vi.mock('@/hooks/useWorkflowStream', async () => {
  const { useSyncExternalStore } = await import('react');
  return { useWorkflowStream: () => useSyncExternalStore(stream.subscribe, stream.get) };
});

// The results view is another engineer's; it only has to be recognisable here.
vi.mock('@/features/trip/results/TripResults', () => ({
  default: (props: { workflow: { workflow_id: string }; tasks: unknown[]; onRerun?: () => void; rerunning?: boolean }) => (
    <div data-testid="trip-results" data-rerunning={String(Boolean(props.rerunning))}>
      results for {props.workflow.workflow_id} with {props.tasks.length} tasks
      <button type="button" onClick={props.onRerun}>
        Plan again
      </button>
    </div>
  ),
}));

beforeEach(() => {
  stream.set(stream.empty);
  window.matchMedia = ((query: string) => ({
    matches: query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
});

function LocationProbe() {
  return <p data-testid="location">{useLocation().pathname}</p>;
}

function renderTrip(id: string) {
  return renderApp(
    <>
      <Routes>
        <Route path="/trips/:id" element={<TripPage />} />
      </Routes>
      <LocationProbe />
    </>,
    { route: `/trips/${id}` },
  );
}

const iso = (msAgo: number) => new Date(Date.now() - msAgo).toISOString();

function ev(seq: number, type: StreamEvent['type'], msAgo: number, payload: Record<string, unknown> = {}): StreamEvent {
  return { workflow_id: 'wf-live', seq, type, payload, ts: iso(msAgo) };
}

/** A run that is going: intake done, flights, hotels and places in flight. */
function liveDetail(status: 'pending' | 'running' = 'running'): WorkflowDetail {
  const [intake] = tripTasks();
  return {
    workflow: {
      ...(TRIP_WORKFLOW as unknown as WorkflowDetail['workflow']),
      workflow_id: 'wf-live',
      status,
      final_answer: null,
      finished_at: null,
      created_at: iso(15_000),
    },
    tasks: [{ ...intake, started_at: iso(14_000), finished_at: iso(11_000) } as WorkflowDetail['tasks'][number]],
    events: [ev(1, 'workflow_started', 15_000)],
  };
}

function liveStream() {
  stream.set({
    ...stream.empty,
    plan: TRIP_WORKFLOW.plan,
    events: [
      ev(1, 'workflow_started', 15_000),
      ev(2, 'task_started', 14_000, { task_id: 1, agent: 'intake_agent', attempt: 1 }),
      ev(3, 'task_completed', 11_000, { task_id: 1, agent: 'intake_agent', summary: 'Trip understood.', warnings: [] }),
      ev(4, 'task_started', 10_500, { task_id: 2, agent: 'flight_agent', attempt: 1 }),
    ],
    taskList: taskList({ 1: { phase: 'success' }, 2: { phase: 'running' }, 3: { phase: 'running' }, 4: { phase: 'running' } }),
    connected: true,
  });
}

function serve(id: string, detail: WorkflowDetail | (() => WorkflowDetail)) {
  server.use(http.get(`/api/workflows/${id}`, () => HttpResponse.json(typeof detail === 'function' ? detail() : detail)));
}

const APPROVAL = {
  request_id: 'req-1',
  workflow_id: 'wf-live',
  tool: 'book_trip',
  args: {
    action: 'Book this trip in the provider sandboxes',
    flight: 'DEL to GOI, 2026-12-20 (return 2026-12-24), 2 traveller(s)',
    hotel: 'Seaside Residency Candolim, 2026-12-20 to 2026-12-24',
    plan_total: 'INR 41,400',
    sandbox: true,
  },
  created_at: new Date().toISOString(),
};

describe('TripPage: the live view', () => {
  it('shows a skeleton first, then the header, the counted step heading and the timeline', async () => {
    serve('wf-live', liveDetail());
    liveStream();
    renderTrip('wf-live');

    expect(screen.getByRole('status', { name: 'Loading your trip' })).toBeInTheDocument();

    const title = await screen.findByRole('heading', { level: 1, name: /Delhi\s*to\s*Goa/ });
    const header = within(title.closest('header') as HTMLElement);
    expect(header.getByText(/20 Dec to 24 Dec, 4 nights/)).toBeInTheDocument();
    expect(header.getByText('2 travellers')).toBeInTheDocument();
    expect(header.getByText(/60,000 budget/)).toBeInTheDocument();
    expect(screen.getByTestId('status-badge')).toHaveTextContent('Planning');
    expect(screen.getByText('Step 2 of 8')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Working on flights, hotels and places in parallel' })).toBeInTheDocument();
    expect(screen.getByText('In parallel')).toBeInTheDocument();
    expect(screen.getByRole('complementary', { name: 'Itinerary preview' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Event log/ })).toBeInTheDocument();
    expect(screen.queryByTestId('trip-results')).not.toBeInTheDocument();
  });

  it('falls back to the raw request text for a hand-typed request', async () => {
    const detail = liveDetail();
    detail.workflow.user_request = 'Somewhere warm for a long weekend in January, about 40k';
    detail.workflow.goal = null;
    serve('wf-live', detail);
    liveStream();
    renderTrip('wf-live');
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Somewhere warm for a long weekend in January, about 40k');
  });

  it('keeps showing progress from the saved record when the live stream is down', async () => {
    serve('wf-live', liveDetail());
    stream.set({ ...stream.empty, error: 'Could not open the event stream (502).' });
    renderTrip('wf-live');
    expect(await screen.findByText('Step 2 of 8')).toBeInTheDocument();
    expect(screen.getByText(/Live updates dropped/)).toBeInTheDocument();
  });

  it('opens the approval dialog when a booking approval is pending, and approve posts approved: true', async () => {
    const user = userEvent.setup();
    serve('wf-live', liveDetail());
    liveStream();
    server.use(http.get('/api/workflows/wf-live/approvals', () => HttpResponse.json({ items: [APPROVAL] })));
    let body: unknown = null;
    server.use(
      http.post('/api/workflows/wf-live/approvals/req-1', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ request_id: 'req-1', approved: true });
      }),
    );
    renderTrip('wf-live');

    const dialog = await screen.findByRole('dialog', { name: 'Ready to book your trip?' });
    expect(dialog).toHaveTextContent('INR 41,400');
    expect(screen.getByTestId('status-badge')).toHaveTextContent('Needs your OK');

    await user.click(within(dialog).getByRole('button', { name: /Approve and book/ }));
    await waitFor(() => expect(body).toEqual({ approved: true }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('deny posts approved: false', async () => {
    const user = userEvent.setup();
    serve('wf-live', liveDetail());
    liveStream();
    server.use(http.get('/api/workflows/wf-live/approvals', () => HttpResponse.json({ items: [APPROVAL] })));
    let body: unknown = null;
    server.use(
      http.post('/api/workflows/wf-live/approvals/req-1', async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ request_id: 'req-1', approved: false });
      }),
    );
    renderTrip('wf-live');
    await user.click(await screen.findByRole('button', { name: 'Deny' }));
    await waitFor(() => expect(body).toEqual({ approved: false }));
  });

  it('keeps the dialog open and says so when the decision does not go through', async () => {
    const user = userEvent.setup();
    serve('wf-live', liveDetail());
    liveStream();
    server.use(
      http.get('/api/workflows/wf-live/approvals', () => HttpResponse.json({ items: [APPROVAL] })),
      http.post('/api/workflows/wf-live/approvals/req-1', () => HttpResponse.json({ detail: 'Approvals are unavailable.' }, { status: 500 })),
    );
    renderTrip('wf-live');
    await user.click(await screen.findByRole('button', { name: /Approve and book/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Approvals are unavailable.');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('stops the run only after a confirm, by posting to the cancel endpoint', async () => {
    const user = userEvent.setup();
    serve('wf-live', liveDetail());
    liveStream();
    let cancelled = 0;
    server.use(
      http.post('/api/workflows/wf-live/cancel', () => {
        cancelled += 1;
        return HttpResponse.json({ status: 'cancelling', workflow_id: 'wf-live' });
      }),
    );
    renderTrip('wf-live');

    await user.click(await screen.findByRole('button', { name: 'Stop' }));
    expect(screen.getByRole('dialog', { name: 'Stop planning this trip?' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Keep planning' }));
    expect(cancelled).toBe(0);

    await user.click(screen.getByRole('button', { name: 'Stop' }));
    await user.click(screen.getByRole('button', { name: 'Stop the run' }));
    await waitFor(() => expect(cancelled).toBe(1));
    expect(await screen.findByRole('button', { name: 'Stopping' })).toBeDisabled();
    expect(screen.getByTestId('status-badge')).toHaveTextContent('Stopping');
  });

  it('fetches the saved record again when a step finishes, so its findings appear at once', async () => {
    let fetches = 0;
    serve('wf-live', () => {
      fetches += 1;
      return liveDetail();
    });
    liveStream();
    renderTrip('wf-live');
    await screen.findByText('Step 2 of 8');
    const before = fetches;

    stream.set({
      ...stream.get(),
      taskList: taskList({ 1: { phase: 'success' }, 2: { phase: 'success' }, 3: { phase: 'running' }, 4: { phase: 'running' } }),
    });
    await waitFor(() => expect(fetches).toBeGreaterThan(before));
  });
});

describe('TripPage: finished runs', () => {
  it('shows the results under a folded "How this was planned" for a finished trip, and no live controls', async () => {
    renderTrip('wf-trip');
    expect(await screen.findByTestId('trip-results')).toHaveTextContent('results for wf-trip with 8 tasks');
    expect(screen.getByRole('button', { name: /How this was planned/ })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('does not poll for approvals or open the stream for a finished trip', async () => {
    let approvalsAsked = 0;
    server.use(
      http.get('/api/workflows/wf-trip/approvals', () => {
        approvalsAsked += 1;
        return HttpResponse.json({ items: [] });
      }),
    );
    renderTrip('wf-trip');
    await screen.findByTestId('trip-results');
    expect(approvalsAsked).toBe(0);
  });

  it('hands over from the live view to the results when the run finishes', async () => {
    let finished = false;
    serve('wf-live', () => {
      if (!finished) return liveDetail();
      return {
        workflow: { ...TRIP_WORKFLOW, workflow_id: 'wf-live', status: 'completed' },
        tasks: tripTasks(),
        events: [ev(1, 'workflow_started', 70_000), ev(2, 'workflow_finished', 1_000, { status: 'completed' })],
      } as unknown as WorkflowDetail;
    });
    liveStream();
    renderTrip('wf-live');
    await screen.findByText('Step 2 of 8');
    expect(screen.queryByTestId('trip-results')).not.toBeInTheDocument();

    finished = true;
    stream.set({
      ...stream.get(),
      finished: true,
      status: 'completed',
      taskList: taskList(Object.fromEntries([1, 2, 3, 4, 5, 6, 7, 8].map((i) => [i, { phase: 'success' as const }]))),
    });

    expect(await screen.findByTestId('trip-results')).toHaveTextContent('results for wf-live');
    expect(screen.queryByText(/Step \d of 8/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /How this was planned/ })).toBeInTheDocument();
  });

  it('plans again from the results by posting a rerun and opening the new trip', async () => {
    const user = userEvent.setup();
    server.use(
      http.post('/api/workflows/wf-trip/rerun', () =>
        HttpResponse.json({ workflow_id: 'wf-again', status: 'pending', rerun_of: 'wf-trip' }, { status: 201 }),
      ),
    );
    renderTrip('wf-trip');
    await user.click(await screen.findByRole('button', { name: 'Plan again' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/trips/wf-again'));
  });
});

describe('TripPage: runs that did not finish', () => {
  function endedDetail(status: 'failed' | 'cancelled' | 'interrupted', warnings: string[]): WorkflowDetail {
    const tasks = tripTasks().slice(0, 4);
    return {
      workflow: {
        ...(TRIP_WORKFLOW as unknown as WorkflowDetail['workflow']),
        workflow_id: 'wf-ended',
        status,
        final_answer: null,
        warnings,
        created_at: iso(60_000),
        finished_at: iso(5_000),
      },
      tasks,
      events: [],
    };
  }

  it('designs the failure: the reason, where it stopped, and a retry that opens the new trip', async () => {
    const user = userEvent.setup();
    const detail = endedDetail('failed', ['critical task(s) failed: [5]']);
    detail.tasks.push({
      task_id: 5,
      agent: 'itinerary_agent',
      status: 'failed',
      result: { status: 'failed', summary: '', claims: [], sources: [], warnings: ['task timed out after 120s'], raw_ref: null, data: null },
    } as WorkflowDetail['tasks'][number]);
    serve('wf-ended', detail);
    server.use(
      http.post('/api/workflows/wf-ended/rerun', () => HttpResponse.json({ workflow_id: 'wf-retry', status: 'pending' }, { status: 201 })),
    );
    renderTrip('wf-ended');

    expect(await screen.findByRole('heading', { name: 'We could not plan this trip' })).toBeInTheDocument();
    expect(screen.getAllByText('task timed out after 120s').length).toBeGreaterThan(0);
    expect(screen.getByText(/It stopped at Itinerary/)).toBeInTheDocument();
    expect(screen.getByTestId('status-badge')).toHaveTextContent('Failed');
    expect(screen.queryByTestId('trip-results')).not.toBeInTheDocument();
    // The steps that never ran are marked as such.
    expect(screen.getByTestId('state-booking')).toHaveTextContent('Not run');

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/trips/wf-retry'));
  });

  it('has its own state for a stopped run', async () => {
    serve('wf-ended', endedDetail('cancelled', ['workflow cancelled by user']));
    renderTrip('wf-ended');
    expect(await screen.findByRole('heading', { name: 'You stopped this run' })).toBeInTheDocument();
    expect(screen.getByTestId('status-badge')).toHaveTextContent('Stopped');
    expect(screen.getByText('workflow cancelled by user')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('has its own state for an interrupted run', async () => {
    serve('wf-ended', endedDetail('interrupted', ['server restarted']));
    renderTrip('wf-ended');
    expect(await screen.findByRole('heading', { name: 'This run was interrupted' })).toBeInTheDocument();
    expect(screen.getByTestId('status-badge')).toHaveTextContent('Interrupted');
  });
});

describe('TripPage: not found and errors', () => {
  it('shows a not-found state for an unknown trip (the backend also answers 404 for someone else\'s)', async () => {
    server.use(http.get('/api/workflows/nope', () => HttpResponse.json({ detail: 'Workflow not found' }, { status: 404 })));
    renderTrip('nope');
    const state = await screen.findByTestId('trip-not-found');
    expect(within(state).getByRole('heading', { name: "We can't find that trip" })).toBeInTheDocument();
    expect(within(state).getByRole('link', { name: 'My trips' })).toHaveAttribute('href', '/trips');
    expect(within(state).getByRole('link', { name: 'Plan a trip' })).toHaveAttribute('href', '/');
  });

  it('shows a friendly error with a retry that loads the trip', async () => {
    const user = userEvent.setup();
    let fail = true;
    server.use(
      http.get('/api/workflows/flaky', () =>
        fail ? HttpResponse.json({ detail: 'boom' }, { status: 500 }) : HttpResponse.json({ ...liveDetail(), workflow: { ...liveDetail().workflow, workflow_id: 'flaky' } }),
      ),
    );
    liveStream();
    renderTrip('flaky');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/something broke on our side/i);
    expect(alert.textContent ?? '').not.toMatch(/Error:|at \w+\.|stack/);

    fail = false;
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Step 2 of 8')).toBeInTheDocument();
  });
});
