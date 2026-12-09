import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ApprovalRequest } from '@/api/types';
import { parseTripRequest } from '@/api/travel';
import { TRIP_REQUEST } from '@/test/trip';

import { APPROVAL_WINDOW_SECONDS, ApprovalDialog, approvalRemainingMs } from './ApprovalDialog';
import { friendlyDates } from './text';
import { EventLog } from './EventLog';
import { FailedState } from './FailedState';
import { ItineraryPreview } from './ItineraryPreview';
import { RunPanel } from './RunPanel';
import { CollapsedTimeline, StepTimeline } from './StepTimeline';
import { StopControl } from './TripHeader';
import { buildRun } from './model';
import { at, ev, finishedRun, liveRun, T0, tripTasks, workflow } from './testHelpers';

// Reduced motion keeps animations from holding elements in the tree during tests.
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

const request = parseTripRequest(TRIP_REQUEST);

describe('RunPanel: the counted header', () => {
  const run = liveRun(
    { 1: { phase: 'success' }, 2: { phase: 'success' }, 3: { phase: 'success' }, 4: { phase: 'running', attempt: 1 } },
    [ev(2, 'task_started', 3, { task_id: 4, agent: 'places_agent', attempt: 1 })],
  );

  it('reads "Step 4 of 8" with the elapsed time and what is happening', () => {
    render(<RunPanel run={run} now={T0 + 37_000} />);
    expect(screen.getByText('Step 4 of 8')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Finding places to eat and see' })).toBeInTheDocument();
    expect(screen.getByTestId('elapsed')).toHaveTextContent('0:37');
  });

  it('announces step changes politely, and keeps the ticking clock out of the live region', () => {
    const { container } = render(<RunPanel run={run} now={T0 + 37_000} />);
    const region = container.querySelector('[aria-live="polite"]')!;
    expect(region).toHaveTextContent('Step 4 of 8');
    expect(region).toHaveTextContent('Finding places to eat and see');
    expect(region).not.toHaveTextContent('0:37');
  });

  it('shows no token counter', () => {
    render(<RunPanel run={run} now={T0 + 37_000} />);
    expect(screen.queryByText(/token/i)).not.toBeInTheDocument();
  });

  it('draws one segment per step, and says how many are finished', () => {
    render(<RunPanel run={run} now={T0} />);
    expect(screen.getByRole('list', { name: '3 of 8 steps finished' }).children).toHaveLength(8);
  });

  it('says so when live updates have dropped', () => {
    render(<RunPanel run={run} now={T0} streamDown />);
    expect(screen.getByText(/live updates dropped/i)).toBeInTheDocument();
  });
});

describe('StepTimeline', () => {
  it('lists the eight steps with their checklist descriptions, flights, hotels and places in parallel', () => {
    const run = liveRun({ 1: { phase: 'success' }, 2: { phase: 'running' }, 3: { phase: 'running' }, 4: { phase: 'running' } });
    render(<StepTimeline run={run} now={T0 + 10_000} />);

    const list = screen.getByRole('list', { name: 'Trip steps' });
    expect(within(list).getByText('In parallel')).toBeInTheDocument();
    for (const text of [
      'Checking dates and travellers',
      'Finding flights',
      'Comparing hotels',
      'Finding places to eat and see',
      'Building your itinerary',
      'Double-checking everything',
      'Writing your trip summary',
    ]) {
      expect(within(list).getByText(text)).toBeInTheDocument();
    }
    // The three parallel steps sit inside the one group.
    const group = list.querySelector('[data-group="parallel"]')!;
    expect(within(group as HTMLElement).getAllByRole('button')).toHaveLength(3);
  });

  it('shows a live state for each step: running with elapsed time, done with duration, waiting', () => {
    const run = liveRun(
      { 1: { phase: 'success' }, 2: { phase: 'running' } },
      [
        ev(2, 'task_started', 1, { task_id: 1, agent: 'intake_agent', attempt: 1 }),
        ev(3, 'task_completed', 4.2, { task_id: 1, agent: 'intake_agent', summary: 'Trip understood.' }),
        ev(4, 'task_started', 5, { task_id: 2, agent: 'flight_agent', attempt: 1 }),
      ],
    );
    render(<StepTimeline run={run} now={T0 + 17_000} />);
    expect(screen.getByTestId('state-intake')).toHaveTextContent('Done 3.2s');
    expect(screen.getByTestId('state-flights')).toHaveTextContent('Running 0:12');
    expect(screen.getByTestId('state-itinerary')).toHaveTextContent('Waiting');
    expect(screen.getByText('Waits for Flights, Hotels, Places')).toBeInTheDocument();
  });

  it('does not offer to expand a step that has not started', async () => {
    const run = liveRun({});
    render(<StepTimeline run={run} now={T0} />);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('expands a finished step to show what it found, and collapses it again', async () => {
    const user = userEvent.setup();
    const { run } = finishedRun();
    render(<StepTimeline run={run} now={T0 + 90_000} />);

    const flights = screen.getByRole('button', { name: /Flights/ });
    expect(flights).toHaveAttribute('aria-expanded', 'false');
    await user.click(flights);
    expect(flights).toHaveAttribute('aria-expanded', 'true');

    const panel = screen.getByRole('region', { name: 'Flights: what it found' });
    expect(panel).toHaveTextContent('Found 1 outbound and 1 return flight.');
    expect(within(panel).getByText('Outbound found')).toBeInTheDocument();
    expect(within(panel).getByText('1 sources')).toBeInTheDocument();

    await user.click(flights);
    expect(flights).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('region', { name: 'Flights: what it found' })).not.toBeInTheDocument();
  });

  it('shows what was booked and the one-booking-per-leg note', async () => {
    const user = userEvent.setup();
    const { run } = finishedRun();
    render(<StepTimeline run={run} now={T0 + 90_000} />);
    await user.click(screen.getByRole('button', { name: /^Booking/ }));

    const panel = screen.getByRole('region', { name: 'Booking: what it found' });
    expect(within(panel).getByText('Flight booking')).toBeInTheDocument();
    expect(within(panel).getByText('Hotel booking')).toBeInTheDocument();
    expect(panel).toHaveTextContent('Reference SBX7QK');
    expect(panel).toHaveTextContent(/never retries/);
    expect(panel).toHaveTextContent('Sandbox booking: no money moved.');
  });

  it('shows the itinerary as what it produced, with no talk of models', async () => {
    const user = userEvent.setup();
    const { run } = finishedRun();
    render(<StepTimeline run={run} now={T0 + 90_000} />);
    await user.click(screen.getByRole('button', { name: /^Itinerary/ }));
    const panel = screen.getByRole('region', { name: 'Itinerary: what it found' });
    expect(within(panel).getByText('Days planned')).toBeInTheDocument();
    expect(within(panel).getByText('Chosen flight')).toBeInTheDocument();
    expect(within(panel).getByText('Chosen hotel')).toBeInTheDocument();
    expect(panel.textContent ?? '').not.toMatch(/\b(model|AI|LLM)\b/i);
  });

  it('shows a retry and why the first attempt failed', async () => {
    const user = userEvent.setup();
    const run = liveRun(
      { 1: { phase: 'success' }, 2: { phase: 'retrying', attempt: 1 }, 3: { phase: 'running' }, 4: { phase: 'running' } },
      [
        ev(2, 'task_started', 3, { task_id: 2, agent: 'flight_agent', attempt: 1 }),
        ev(3, 'task_retrying', 8, { task_id: 2, attempt: 1, error: 'task timed out after 90s' }),
      ],
    );
    render(<StepTimeline run={run} now={T0 + 9_000} />);
    expect(screen.getByTestId('state-flights')).toHaveTextContent('Retry 2 of 2');
    await user.click(screen.getByRole('button', { name: /Flights/ }));
    expect(screen.getByRole('region', { name: 'Flights: what it found' })).toHaveTextContent(
      'The first attempt failed: task timed out after 90s',
    );
  });

  it('marks a failed step and lists its warning', async () => {
    const user = userEvent.setup();
    const run = liveRun({ 1: { phase: 'success' }, 3: { phase: 'failed', warnings: ['Hotel provider is down'] } });
    render(<StepTimeline run={run} now={T0} defaultExpanded={['hotels']} />);
    expect(screen.getByTestId('state-hotels')).toHaveTextContent('Failed');
    expect(screen.getByRole('region', { name: 'Hotels: what it found' })).toHaveTextContent('Hotel provider is down');
    await user.click(screen.getByRole('button', { name: /Hotels/ }));
    expect(screen.queryByRole('region', { name: 'Hotels: what it found' })).not.toBeInTheDocument();
  });

  it('marks the booking step as needing approval', () => {
    const run = liveRun(
      { 1: { phase: 'success' }, 2: { phase: 'success' }, 3: { phase: 'success' }, 4: { phase: 'success' }, 5: { phase: 'success' }, 6: { phase: 'running' } },
      [],
      [],
      true,
    );
    render(<StepTimeline run={run} now={T0} />);
    expect(screen.getByTestId('state-booking')).toHaveTextContent('Needs your approval');
  });
});

describe('StepTimeline: review before booking', () => {
  /** A finished run whose booking step answered "not booked yet". */
  function pendingRun(bookingStatus: 'pending' | 'booking' = 'pending') {
    const { tasks, workflow: wf } = finishedRun();
    const booking = tasks.find((t) => t.task_id === 6)!;
    if (bookingStatus === 'pending') {
      booking.result = {
        ...booking.result!,
        summary: 'Not booked yet. Review the plan, then book it when you are happy.',
        data: {
          kind: 'booking',
          sandbox: true,
          status: 'pending',
          flight: { status: 'pending', message: 'Not booked yet.' },
          hotel: { status: 'pending', message: 'Not booked yet.' },
          notes: [],
        },
      };
    } else {
      booking.status = 'running';
      booking.result = null;
    }
    const events = [ev(1, 'workflow_started', 0), ev(2, 'workflow_finished', 72, { status: 'completed' })];
    return buildRun({ workflow: { ...wf, booking_status: bookingStatus }, tasks, events });
  }

  it('step 6 reads "Waiting for your go-ahead", not "Not run" or "Skipped"', () => {
    render(<StepTimeline run={pendingRun()} now={T0 + 99_000} />);
    const row = screen.getByTestId('state-booking');
    expect(row).toHaveTextContent('Waiting for your go-ahead');
    expect(row).not.toHaveTextContent(/skipped|not run/i);
    expect(document.querySelector('li[data-step="booking"]')).toHaveAttribute('data-status', 'held');
    // Everything around it finished.
    expect(document.querySelector('li[data-step="itinerary"]')).toHaveAttribute('data-status', 'done');
    expect(document.querySelector('li[data-step="response"]')).toHaveAttribute('data-status', 'done');
  });

  it('the segment bar counts it as settled and names it in words', () => {
    render(<RunPanel run={pendingRun()} now={T0 + 99_000} />);
    expect(screen.getByRole('list', { name: '8 of 8 steps finished' })).toBeInTheDocument();
    expect(screen.getByText('Booking: waiting for your go-ahead')).toBeInTheDocument();
  });

  it('a booking the traveller started shows as running even though the run is over', () => {
    render(<StepTimeline run={pendingRun('booking')} now={T0 + 99_000} />);
    expect(document.querySelector('li[data-step="booking"]')).toHaveAttribute('data-status', 'running');
    expect(screen.getByTestId('state-booking')).not.toHaveTextContent(/failed/i);
  });

  it('the folded timeline of a plan that waits still shows eight steps', async () => {
    const user = userEvent.setup();
    render(<CollapsedTimeline run={pendingRun()} now={T0 + 999_999} />);
    await user.click(screen.getByRole('button', { name: /How this was planned/ }));
    expect(screen.getByTestId('state-booking')).toHaveTextContent('Waiting for your go-ahead');
  });

  it('the preview says the trip is not booked yet, not that nothing was booked', () => {
    const run = pendingRun();
    render(<ItineraryPreview run={run} request={request} />);
    expect(screen.getByText('Not booked yet. You decide when to book.')).toBeInTheDocument();
    expect(screen.queryByText('Nothing was booked.')).not.toBeInTheDocument();
  });
});

describe('CollapsedTimeline', () => {
  it('folds the finished run into "How this was planned, 8 steps, 1m 12s" and opens on demand', async () => {
    const user = userEvent.setup();
    const { run } = finishedRun();
    render(<CollapsedTimeline run={run} now={T0 + 999_999} />);

    const toggle = screen.getByRole('button', { name: /How this was planned/ });
    expect(toggle).toHaveTextContent('8 steps, 1m 12s');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('list', { name: 'Trip steps' })).not.toBeInTheDocument();

    await user.click(toggle);
    expect(screen.getByRole('list', { name: 'Trip steps' })).toBeInTheDocument();
  });
});

describe('ApprovalDialog', () => {
  const created = at(0);
  const approval: ApprovalRequest = {
    request_id: 'req-1',
    workflow_id: 'wf-trip',
    tool: 'book_trip',
    args: {
      action: 'Book this trip in the provider sandboxes',
      flight: 'DEL to GOI, 2026-12-20 (return 2026-12-24), 2 traveller(s)',
      hotel: 'Seaside Residency Candolim, 2026-12-20 to 2026-12-24',
      plan_total: 'INR 41,400',
      sandbox: true,
    },
    created_at: created,
  };

  function setup(overrides: Partial<Parameters<typeof ApprovalDialog>[0]> = {}) {
    const onDecide = vi.fn();
    render(<ApprovalDialog approval={approval} now={T0} deciding={false} error={null} onDecide={onDecide} {...overrides} />);
    return { onDecide };
  }

  it('shows a human summary: flight, hotel, total and the sandbox note', () => {
    setup();
    const dialog = screen.getByRole('dialog', { name: 'Ready to book your trip?' });
    // Dates read as "20 Dec", not as ISO strings that break across lines.
    expect(dialog).toHaveTextContent('DEL to GOI, 20 Dec (return 24 Dec), 2 traveller(s)');
    expect(dialog).not.toHaveTextContent('2026-12-20');
    expect(dialog).toHaveTextContent('Seaside Residency Candolim, 20 Dec to 24 Dec');
    expect(dialog).toHaveTextContent('INR 41,400');
    expect(dialog).toHaveTextContent('SANDBOX');
    expect(dialog).toHaveTextContent('No money moves');
    expect(dialog).toHaveTextContent('Nothing is booked until you approve');
  });

  it('approve and deny report the request id and the decision', async () => {
    const user = userEvent.setup();
    const { onDecide } = setup();
    await user.click(screen.getByRole('button', { name: /Approve and book/ }));
    expect(onDecide).toHaveBeenLastCalledWith('req-1', true);
    await user.click(screen.getByRole('button', { name: 'Deny' }));
    expect(onDecide).toHaveBeenLastCalledWith('req-1', false);
  });

  it('counts down from the 300 second window, measured from created_at', () => {
    expect(APPROVAL_WINDOW_SECONDS).toBe(300);
    expect(approvalRemainingMs(created, T0)).toBe(300_000);
    expect(approvalRemainingMs(created, T0 + 100_000)).toBe(200_000);
    expect(approvalRemainingMs(created, T0 + 400_000)).toBe(0);
    // A browser clock behind the server's must not show more than the window.
    expect(approvalRemainingMs(created, T0 - 60_000)).toBe(300_000);
    expect(approvalRemainingMs(null, T0)).toBe(300_000);
  });

  it('shows the time left', () => {
    setup({ now: T0 + 100_000 });
    expect(screen.getByTestId('approval-countdown')).toHaveTextContent('3:20');
    expect(screen.getByText(/Skips booking automatically in/)).toBeInTheDocument();
  });

  it('disables the buttons and says so when the time runs out', () => {
    setup({ now: T0 + 301_000 });
    expect(screen.getByTestId('approval-countdown')).toHaveTextContent('0:00');
    expect(screen.getByText('No answer in time')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Approve and book/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Deny' })).toBeDisabled();
  });

  it('cannot be dismissed by Escape or a click outside, and has no close button', async () => {
    const user = userEvent.setup();
    const { onDecide } = setup();
    await user.keyboard('{Escape}');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    // Radix puts pointer-events: none on the body while a modal is open, so dispatch the outside
    // press directly. It registers its listener on the next tick, hence the short wait.
    await new Promise((resolve) => setTimeout(resolve, 20));
    fireEvent.pointerDown(document.body);
    fireEvent.click(document.body);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument();
    expect(onDecide).not.toHaveBeenCalled();
  });

  it('falls back to key and value pairs when the args are not the usual shape', () => {
    setup({ approval: { ...approval, args: { destination: 'Goa', travellers: 2 } } });
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('Destination')).toBeInTheDocument();
    expect(within(dialog).getByText('Goa')).toBeInTheDocument();
    expect(within(dialog).getByText('Travellers')).toBeInTheDocument();
    expect(within(dialog).getByText('2')).toBeInTheDocument();
    expect(dialog).toHaveTextContent('not marked as a sandbox booking');
  });

  it('shows a failed decision without closing', () => {
    setup({ error: 'That did not go through. Try again.' });
    expect(screen.getByRole('alert')).toHaveTextContent('That did not go through');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('renders nothing when there is no approval', () => {
    setup({ approval: null });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('friendlyDates', () => {
  it('rewrites ISO dates in a sentence and leaves everything else alone', () => {
    expect(friendlyDates('DEL to GOI, 2026-12-20 (return 2026-12-24)')).toBe('DEL to GOI, 20 Dec (return 24 Dec)');
    expect(friendlyDates('INR 41,400 for 2 travellers')).toBe('INR 41,400 for 2 travellers');
    expect(friendlyDates('ref 2026-13-45')).toBe('ref 2026-13-45');
  });
});

describe('StopControl', () => {
  it('asks before stopping, and only stops when confirmed', async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(<StopControl onCancel={onCancel} cancelling={false} />);

    await user.click(screen.getByRole('button', { name: 'Stop' }));
    expect(screen.getByRole('dialog', { name: 'Stop planning this trip?' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Keep planning' }));
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Stop' }));
    await user.click(screen.getByRole('button', { name: 'Stop the run' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('reads "Stopping" and cannot be pressed again once the request is in', () => {
    render(<StopControl onCancel={() => {}} cancelling />);
    expect(screen.getByRole('button', { name: 'Stopping' })).toBeDisabled();
  });
});

describe('FailedState', () => {
  const wrap = (ui: React.ReactElement) => render(<MemoryRouter>{ui}</MemoryRouter>);

  it('names the step that ended the run, quotes the reason and offers a retry', async () => {
    const user = userEvent.setup();
    const onRerun = vi.fn();
    const run = liveRun({ 1: { phase: 'success' }, 5: { phase: 'failed', warnings: ['task timed out after 120s'] } });
    const failed = workflow({ status: 'failed', warnings: ['critical task(s) failed: [5]'] });
    // Settle the run as the page would once the record says it is over.
    const settled = { ...run, terminal: true, failedStep: run.steps.find((s) => s.def.key === 'itinerary') ?? null };

    wrap(<FailedState workflow={failed} run={settled} onRerun={onRerun} rerunning={false} />);
    expect(screen.getByRole('heading', { name: 'We could not plan this trip' })).toBeInTheDocument();
    expect(screen.getByText(/It stopped at Itinerary/)).toBeInTheDocument();
    // The failed step's own reason, not the backend's generic wrapper line.
    expect(screen.getByText('task timed out after 120s')).toBeInTheDocument();
    expect(screen.queryByText('critical task(s) failed: [5]')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Plan a different trip' })).toHaveAttribute('href', '/');

    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(onRerun).toHaveBeenCalled();
  });

  it.each([
    ['cancelled', 'You stopped this run'],
    ['interrupted', 'This run was interrupted'],
  ] as const)('has its own wording for a %s run', (status, title) => {
    wrap(<FailedState workflow={workflow({ status, warnings: [] })} run={liveRun({})} onRerun={() => {}} rerunning={false} />);
    expect(screen.getByRole('heading', { name: title })).toBeInTheDocument();
    expect(screen.queryByText('Reason given')).not.toBeInTheDocument();
  });
});

describe('EventLog', () => {
  const events = [
    ev(1, 'workflow_started', 0),
    ev(2, 'task_started', 1, { task_id: 1, agent: 'intake_agent', attempt: 1 }),
    ev(3, 'llm_call', 2, { totals: { total_tokens: 900 } }),
    ev(4, 'task_completed', 3, { task_id: 1, agent: 'intake_agent', summary: 'Trip understood.', warnings: [] }),
  ];

  it('is collapsed by default, with the latest line and a count in its header', () => {
    render(<EventLog events={events} run={liveRun({})} />);
    const toggle = screen.getByRole('button', { name: /Event log/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByTestId('event-count')).toHaveTextContent('3');
    expect(toggle).toHaveTextContent('Intake done: Trip understood.');
  });

  it('lists events newest first with timestamps, and never shows llm_call', async () => {
    const user = userEvent.setup();
    render(<EventLog events={events} run={liveRun({})} />);
    await user.click(screen.getByRole('button', { name: /Event log/ }));

    const items = within(screen.getByRole('list', { name: 'Events, newest first' })).getAllByRole('listitem');
    expect(items.map((li) => li.textContent)).toEqual([
      expect.stringContaining('Intake done: Trip understood.'),
      expect.stringContaining('Intake started'),
      expect.stringContaining('Run started'),
    ]);
    expect(items[0].querySelector('time')?.textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
    expect(screen.queryByText(/token|model call/i)).not.toBeInTheDocument();
  });

  it('says so when nothing has happened yet', async () => {
    const user = userEvent.setup();
    render(<EventLog events={[]} run={null} />);
    await user.click(screen.getByRole('button', { name: /Event log/ }));
    expect(screen.getByText(/Nothing has happened yet/)).toBeInTheDocument();
  });
});

describe('ItineraryPreview: never empty, fills in as steps finish', () => {
  it('shows the route and dates from the request before anything has finished', () => {
    render(<ItineraryPreview run={liveRun({})} request={request} live={false} />);
    const preview = screen.getByRole('complementary', { name: 'Itinerary preview' });
    expect(preview).toHaveTextContent('Delhi');
    expect(preview).toHaveTextContent('Goa');
    expect(preview).toHaveTextContent('20 Dec to 24 Dec');
    expect(preview).toHaveTextContent('2 travellers');
    // Every part is a placeholder that says what is coming.
    expect(within(preview).getByRole('region', { name: 'Flights' })).toHaveAttribute('data-ready', 'false');
    expect(screen.getByText(/Fares appear here/)).toBeInTheDocument();
    expect(screen.getByText(/Your days are arranged once/)).toBeInTheDocument();
  });

  it('copes with a hand-typed request that could not be read', () => {
    render(<ItineraryPreview run={liveRun({})} request={null} live={false} />);
    expect(screen.getByRole('complementary', { name: 'Itinerary preview' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Flights' })).toBeInTheDocument();
  });

  it('shows the airports intake resolved, and the cheapest flights once flights are done', () => {
    const tasks = tripTasks().slice(0, 2);
    const run = liveRun({ 1: { phase: 'success' }, 2: { phase: 'success' } }, [], tasks);
    render(<ItineraryPreview run={run} request={request} live={false} />);

    expect(screen.getByRole('group', { name: /Delhi to Goa/ })).toBeInTheDocument();
    const flights = screen.getByRole('region', { name: 'Flights' });
    expect(flights).toHaveAttribute('data-ready', 'true');
    expect(flights).toHaveTextContent('Cheapest found so far');
    expect(flights).toHaveTextContent('IndiGo 6E 6093');
    expect(flights).toHaveTextContent('per person');
    // Hotels have not finished: still a placeholder.
    expect(screen.getByRole('region', { name: 'Hotel' })).toHaveAttribute('data-ready', 'false');
  });

  it('shows the hotel as soon as hotels finish', () => {
    const tasks = tripTasks().slice(0, 3);
    const run = liveRun({ 1: { phase: 'success' }, 2: { phase: 'success' }, 3: { phase: 'success' } }, [], tasks);
    render(<ItineraryPreview run={run} request={request} live={false} />);
    const hotel = screen.getByRole('region', { name: 'Hotel' });
    expect(hotel).toHaveAttribute('data-ready', 'true');
    expect(hotel).toHaveTextContent('Seaside Residency Candolim');
    expect(hotel).toHaveTextContent('whole stay');
  });

  it('shows the chosen plan, the days and the budget once the itinerary is built, and the booking once made', () => {
    const { run } = finishedRun();
    render(<ItineraryPreview run={run} request={request} live={false} />);
    expect(screen.getByRole('region', { name: 'Flights' })).toHaveTextContent('Chosen for your plan');
    expect(screen.getByRole('region', { name: 'Day by day' })).toHaveAttribute('data-ready', 'true');
    expect(screen.getByRole('region', { name: 'Day by day' })).toHaveTextContent('Day 1');
    expect(screen.getByRole('region', { name: 'Budget' })).toHaveTextContent('left for food, local transport and activities');
    const booking = screen.getByRole('region', { name: 'Booking' });
    expect(booking).toHaveTextContent('Flight and hotel booked.');
    expect(booking).toHaveTextContent('SBX7QK');
    expect(booking).toHaveTextContent('SANDBOX');
  });

  it('says what happened when a part could not be found, instead of leaving a blank', () => {
    const run = liveRun({ 1: { phase: 'success' }, 3: { phase: 'failed', warnings: ['down'] } });
    render(<ItineraryPreview run={run} request={request} live={false} />);
    expect(screen.getByText(/No bookable hotel was found/)).toBeInTheDocument();
  });
});
