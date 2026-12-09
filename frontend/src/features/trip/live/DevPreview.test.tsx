import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import DevPreview from './DevPreview';
import { buildRun } from './model';
import { APPROVAL_AT, AUTO_APPROVE_AFTER, SIM_PLAN, scriptFor, snapshotAt } from './simulation';

vi.mock('@/features/trip/results/TripResults', () => ({
  default: (props: { workflow: { workflow_id: string; status: string } }) => (
    <div data-testid="trip-results">
      results for {props.workflow.workflow_id} ({props.workflow.status})
    </div>
  ),
}));

beforeEach(() => {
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

function renderPreview() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <DevPreview />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('the scripted run', () => {
  const base = Date.parse('2026-11-15T09:00:00Z');
  const approved = { at: APPROVAL_AT + AUTO_APPROVE_AFTER, approved: true };

  it('completes in about 20 seconds when the booking is approved', () => {
    const script = scriptFor('success', approved);
    expect(script.endsAt).toBeGreaterThanOrEqual(19);
    expect(script.endsAt).toBeLessThanOrEqual(22);
  });

  it('waits on the approval for as long as nobody decides', () => {
    const script = scriptFor('success', null);
    expect(script.endsAt).toBeNull();
    const snap = snapshotAt(script, 60, base);
    expect(snap.approval?.tool).toBe('book_trip');
    expect(snap.workflow.status).toBe('running');
  });

  it('runs flights, hotels and places side by side, retries flights once, and plans before it books', () => {
    const script = scriptFor('success', approved);
    const at = (t: number) => {
      const snap = snapshotAt(script, t, base);
      return buildRun({ workflow: snap.workflow, tasks: snap.tasks, events: snap.events, approvalPending: snap.approval !== null });
    };
    const statuses = (t: number) => Object.fromEntries(at(t).steps.map((s) => [s.def.key, s.status]));

    expect(statuses(0.2)).toMatchObject({ intake: 'pending' });
    expect(statuses(1.5)).toMatchObject({ intake: 'running', flights: 'pending' });
    expect(statuses(3.5)).toMatchObject({ intake: 'done', flights: 'running', hotels: 'running', places: 'running' });
    expect(statuses(4.9)).toMatchObject({ flights: 'retrying', hotels: 'running', places: 'running' });
    expect(statuses(6.4)).toMatchObject({ flights: 'running', hotels: 'running', places: 'done' });
    expect(at(6.4).steps.find((s) => s.def.key === 'flights')!.attempt).toBe(2);
    expect(statuses(9)).toMatchObject({ flights: 'done', hotels: 'done', places: 'done', itinerary: 'running' });
    expect(statuses(13.6)).toMatchObject({ itinerary: 'done', booking: 'running' });
    expect(at(13.6).awaitingApproval).toBe(true);
    expect(statuses(21)).toEqual({
      intake: 'done', flights: 'done', hotels: 'done', places: 'done',
      itinerary: 'done', booking: 'done', verification: 'done', response: 'done',
    });
  });

  it('skips the booking, and still finishes, when the approval is denied', () => {
    const script = scriptFor('success', { at: 14, approved: false });
    const snap = snapshotAt(script, 30, base);
    const run = buildRun({ workflow: snap.workflow, tasks: snap.tasks, events: snap.events });
    expect(run.steps.find((s) => s.def.key === 'booking')!.status).toBe('skipped');
    expect(run.steps.find((s) => s.def.key === 'response')!.status).toBe('done');
    expect(snap.workflow.status).toBe('completed_with_warnings');
  });

  it('review before booking: no approval is asked for, the booking step waits for a go-ahead, and the run ends cleanly', () => {
    const script = scriptFor('review', null);
    expect(script.endsAt).not.toBeNull();
    expect(script.events.some((e) => e.type === 'approval_requested')).toBe(false);

    const snap = snapshotAt(script, 99, base);
    const run = buildRun({ workflow: snap.workflow, tasks: snap.tasks, events: snap.events });
    expect(snap.approval).toBeNull();
    expect(snap.workflow.status).toBe('completed');
    expect(snap.workflow.booking_status).toBe('pending');
    expect(snap.workflow.can_book).toBe(true);
    const booking = run.steps.find((s) => s.def.key === 'booking')!;
    expect(booking.status).toBe('held');
    expect(booking.summary).toBe('Not booked yet. Review the plan, then book it when you are happy.');
    expect(run.steps.filter((s) => s.def.key !== 'booking').every((s) => s.status === 'done')).toBe(true);
    // The alternatives the page needs for "Change flight" and "Change hotel".
    expect(snap.alternatives?.flights.outbound.options.length).toBeGreaterThan(1);
    expect(snap.alternatives?.hotels.options.find((o) => o.selected)?.name).toBe('Seaside Residency Candolim');
  });

  it('review before booking: nothing to decide while the run is still going', () => {
    const snap = snapshotAt(scriptFor('review', null), 13.1, base);
    expect(snap.approval).toBeNull();
    expect(snap.alternatives).toBeNull();
    expect(snap.workflow.status).toBe('running');
  });

  it('fails on the itinerary in the failure scenario, with the later steps never run', () => {
    const snap = snapshotAt(scriptFor('failure', null), 99, base);
    const run = buildRun({ workflow: snap.workflow, tasks: snap.tasks, events: snap.events });
    expect(snap.workflow.status).toBe('failed');
    expect(run.failedStep?.def.key).toBe('itinerary');
    expect(run.steps.filter((s) => s.status === 'skipped').map((s) => s.def.key)).toEqual(['booking', 'verification', 'response']);
  });

  it('stops mid-run in the cancelled scenario', () => {
    const snap = snapshotAt(scriptFor('cancelled', null), 99, base);
    const run = buildRun({ workflow: snap.workflow, tasks: snap.tasks, events: snap.events });
    expect(snap.workflow.status).toBe('cancelled');
    expect(run.steps.filter((s) => s.status === 'stopped').length).toBeGreaterThan(0);
    expect(run.failedStep).toBeNull();
  });

  it('uses the same eight steps and ids as the real plan', () => {
    expect(SIM_PLAN.tasks.map((t) => t.assigned_agent)).toEqual([
      'intake_agent', 'flight_agent', 'hotel_agent', 'places_agent',
      'itinerary_agent', 'booking_agent', 'verification_agent', 'response_agent',
    ]);
    expect(SIM_PLAN.tasks.find((t) => t.assigned_agent === 'booking_agent')!.max_retries).toBe(0);
  });
});

describe('DevPreview: not booked', () => {
  it('shows the finished trip with the review bar, and says plainly that the preview has no server', async () => {
    const user = userEvent.setup();
    renderPreview();
    await user.click(screen.getByRole('radio', { name: 'Not booked' }));
    expect(await screen.findByTestId('trip-results')).toBeInTheDocument();
  });
});

describe('DevPreview', () => {
  it('plays the run from the start, and says nothing is calling the API', () => {
    renderPreview();
    expect(screen.getByText('Simulated, no API calls')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Play', checked: true })).toBeInTheDocument();
    expect(screen.getByText('Step 1 of 8')).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/Delhi\s*to\s*Goa/);
  });

  it.each([
    ['Running', /Step 3 of 8/],
    ['Retrying', /Step 2 of 8/],
  ] as const)('freezes on the %s state', async (name, step) => {
    const user = userEvent.setup();
    renderPreview();
    await user.click(screen.getByRole('radio', { name }));
    expect(await screen.findByText(step)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
  });

  it('shows a retry in the Retrying state', async () => {
    const user = userEvent.setup();
    renderPreview();
    await user.click(screen.getByRole('radio', { name: 'Retrying' }));
    expect(await screen.findByTestId('state-flights')).toHaveTextContent('Retry 2 of 2');
  });

  it('freezes on the approval, which can only be answered, and carries on once approved', async () => {
    const user = userEvent.setup();
    renderPreview();
    await user.click(screen.getByRole('radio', { name: 'Approval' }));
    const dialog = await screen.findByRole('dialog', { name: 'Ready to book your trip?' });
    expect(dialog).toHaveTextContent('Seaside Residency Candolim');
    await user.click(within(dialog).getByRole('button', { name: /Approve and book/ }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows the designed failure and stopped states, and the results when finished', async () => {
    const user = userEvent.setup();
    renderPreview();

    await user.click(screen.getByRole('radio', { name: 'Failed' }));
    expect(await screen.findByRole('heading', { name: 'We could not plan this trip' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Stopped' }));
    expect(await screen.findByRole('heading', { name: 'You stopped this run' })).toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Finished' }));
    expect(await screen.findByTestId('trip-results')).toHaveTextContent('results for sim-run (completed)');
    expect(screen.getByRole('button', { name: /How this was planned/ })).toBeInTheDocument();
  });

  it('pressing Stop in the preview ends the run as stopped', async () => {
    const user = userEvent.setup();
    renderPreview();
    await user.click(screen.getByRole('radio', { name: 'Running' }));
    await user.click(await screen.findByRole('button', { name: 'Stop' }));
    await user.click(screen.getByRole('button', { name: 'Stop the run' }));
    expect(await screen.findByRole('heading', { name: 'You stopped this run' })).toBeInTheDocument();
  });
});
