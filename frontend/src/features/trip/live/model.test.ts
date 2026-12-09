import { describe, expect, it } from 'vitest';

import type { StreamEvent, Workflow, WorkflowTask } from '@/api/types';
import type { TaskState } from '@/hooks/useWorkflowStream';
import { TRIP_WORKFLOW, tripTasks } from '@/test/trip';

import { buildLog } from './events';
import { findingsFor } from './extract';
import {
  buildRun,
  elapsedMs,
  isFinishedWell,
  isTerminalStatus,
  stepByKey,
  type RunInputs,
  type StreamSnapshot,
} from './model';
import { checkLabel, cleanSummary, friendlyDates } from './text';
import { formatClockElapsed, formatSpan, parseTs } from './time';

const T0 = Date.parse('2026-11-15T09:00:00Z');
const at = (seconds: number) => new Date(T0 + seconds * 1000).toISOString();

const PLAN = TRIP_WORKFLOW.plan;

function workflow(overrides: Partial<Workflow> = {}): Workflow {
  return { ...(TRIP_WORKFLOW as unknown as Workflow), status: 'running', finished_at: null, plan: PLAN, ...overrides };
}

function ev(seq: number, type: StreamEvent['type'], seconds: number, payload: Record<string, unknown> = {}): StreamEvent {
  return { workflow_id: 'wf-trip', seq, type, payload, ts: at(seconds) };
}

function task(task_id: number, agent: string, phase: TaskState['phase'], extra: Partial<TaskState> = {}): TaskState {
  return { task_id, agent, description: '', phase, attempt: phase === 'pending' ? 0 : 1, warnings: [], ...extra };
}

const PENDING_LIST: TaskState[] = PLAN.tasks.map((t) => task(t.task_id, t.assigned_agent, 'pending'));

function snapshot(list: TaskState[], extra: Partial<StreamSnapshot> = {}): StreamSnapshot {
  return {
    taskList: list,
    plan: PLAN as unknown as StreamSnapshot['plan'],
    finished: false,
    status: 'streaming',
    ...extra,
  };
}

function withPhases(phases: Record<number, Partial<TaskState> & { phase: TaskState['phase'] }>): TaskState[] {
  return PENDING_LIST.map((t) => (phases[t.task_id] ? { ...t, ...phases[t.task_id] } : t));
}

function inputs(over: Partial<RunInputs> = {}): RunInputs {
  return { workflow: workflow(), tasks: [], events: [], stream: null, approvalPending: false, ...over };
}

describe('buildRun: stream events to step states', () => {
  it('starts with all eight steps pending and "Step 1 of 8"', () => {
    const run = buildRun(inputs({ stream: snapshot(PENDING_LIST) }));
    expect(run.steps).toHaveLength(8);
    expect(run.steps.every((s) => s.status === 'pending')).toBe(true);
    expect(run.current).toBe(1);
    expect(run.total).toBe(8);
    expect(run.headline).toBe('Getting things ready');
    expect(run.steps.map((s) => s.def.title)).toEqual([
      'Intake', 'Flights', 'Hotels', 'Places', 'Itinerary', 'Booking', 'Verification', 'Answer',
    ]);
  });

  it('moves a step from pending to running to done', () => {
    const events = [ev(1, 'workflow_started', 0), ev(2, 'task_started', 1, { task_id: 1, agent: 'intake_agent', attempt: 1 })];
    const running = buildRun(inputs({ events, stream: snapshot(withPhases({ 1: { phase: 'running' } })) }));
    const intake = stepByKey(running, 'intake')!;
    expect(intake.status).toBe('running');
    expect(intake.startedAt).toBe(T0 + 1000);
    expect(running.headline).toBe('Checking dates and travellers');
    expect(running.current).toBe(1);

    const doneEvents = [...events, ev(3, 'task_completed', 4, { task_id: 1, agent: 'intake_agent', summary: 'Trip understood.' })];
    const done = buildRun(
      inputs({ events: doneEvents, stream: snapshot(withPhases({ 1: { phase: 'success', summary: 'Trip understood.' } })) }),
    );
    const finished = stepByKey(done, 'intake')!;
    expect(finished.status).toBe('done');
    expect(finished.durationMs).toBe(3000);
    expect(finished.summary).toBe('Trip understood.');
    expect(done.current).toBe(2);
    expect(done.resolved).toBe(1);
  });

  it('shows the three parallel steps running together', () => {
    const run = buildRun(
      inputs({
        stream: snapshot(
          withPhases({
            1: { phase: 'success' },
            2: { phase: 'running' },
            3: { phase: 'running' },
            4: { phase: 'running' },
          }),
        ),
      }),
    );
    expect(run.running.map((s) => s.def.key)).toEqual(['flights', 'hotels', 'places']);
    expect(run.steps.filter((s) => s.def.group === 'parallel')).toHaveLength(3);
    expect(run.headline).toBe('Working on flights, hotels and places in parallel');
    expect(run.current).toBe(2);
  });

  it('counts "Step 4 of 8" once intake and two parallel steps are done', () => {
    const run = buildRun(
      inputs({
        stream: snapshot(
          withPhases({ 1: { phase: 'success' }, 2: { phase: 'success' }, 3: { phase: 'success' }, 4: { phase: 'running' } }),
        ),
      }),
    );
    expect(run.resolved).toBe(3);
    expect(run.current).toBe(4);
    expect(run.headline).toBe('Finding places to eat and see');
  });

  it('shows a retry, with the reason and the attempt', () => {
    const events = [
      ev(1, 'task_started', 1, { task_id: 2, agent: 'flight_agent', attempt: 1 }),
      ev(2, 'task_retrying', 5, { task_id: 2, attempt: 1, error: 'task timed out after 90s' }),
    ];
    const run = buildRun(
      inputs({ events, stream: snapshot(withPhases({ 1: { phase: 'success' }, 2: { phase: 'retrying', attempt: 1 } })) }),
    );
    const flights = stepByKey(run, 'flights')!;
    expect(flights.status).toBe('retrying');
    expect(flights.retryReason).toBe('task timed out after 90s');
    expect(flights.maxAttempts).toBe(2);
    expect(run.headline).toBe('Retrying flights');
    expect(run.running).toHaveLength(1);
  });

  it('marks an optional failure as failed without stopping the run', () => {
    const run = buildRun(
      inputs({
        stream: snapshot(
          withPhases({ 1: { phase: 'success' }, 3: { phase: 'failed', warnings: ['Hotel provider is down'] } }),
        ),
      }),
    );
    const hotels = stepByKey(run, 'hotels')!;
    expect(hotels.status).toBe('failed');
    expect(hotels.critical).toBe(false);
    expect(hotels.warnings).toEqual(['Hotel provider is down']);
    expect(run.failedStep).toBeNull();
  });

  it('reports the critical step that ended the run, and skips what never ran', () => {
    const run = buildRun(
      inputs({
        workflow: workflow({ status: 'failed', warnings: ['critical task(s) failed: [5]'] }),
        stream: snapshot(
          withPhases({
            1: { phase: 'success' },
            2: { phase: 'success' },
            3: { phase: 'success' },
            4: { phase: 'success' },
            5: { phase: 'failed', warnings: ['failed after 2 attempt(s): model unavailable'] },
          }),
          { finished: true, status: 'failed' },
        ),
      }),
    );
    expect(run.terminal).toBe(true);
    expect(run.failedStep?.def.key).toBe('itinerary');
    expect(stepByKey(run, 'booking')!.status).toBe('skipped');
    expect(stepByKey(run, 'response')!.status).toBe('skipped');
    expect(run.headline).toBe('This run could not finish');
  });

  it('marks a step that was running when the run was cancelled as stopped, not failed', () => {
    const run = buildRun(
      inputs({
        workflow: workflow({ status: 'cancelled' }),
        stream: snapshot(withPhases({ 1: { phase: 'success' }, 2: { phase: 'running' } }), { finished: true, status: 'cancelled' }),
      }),
    );
    const flights = stepByKey(run, 'flights')!;
    expect(flights.status).toBe('stopped');
    expect(stepByKey(run, 'itinerary')!.status).toBe('skipped');
    expect(run.failedStep).toBeNull();
    expect(run.headline).toBe('You stopped this run');
  });

  it('also marks cut-off steps as stopped when the run was interrupted by a restart', () => {
    const run = buildRun(
      inputs({
        workflow: workflow({ status: 'interrupted' }),
        stream: snapshot(withPhases({ 1: { phase: 'success' }, 2: { phase: 'running' }, 3: { phase: 'retrying' } }), {
          finished: true,
          status: 'interrupted',
        }),
      }),
    );
    expect(stepByKey(run, 'flights')!.status).toBe('stopped');
    expect(stepByKey(run, 'hotels')!.status).toBe('stopped');
  });

  it('still calls an in-flight step failed when the run itself failed', () => {
    const run = buildRun(
      inputs({
        workflow: workflow({ status: 'failed' }),
        stream: snapshot(withPhases({ 1: { phase: 'success' }, 2: { phase: 'running' } }), { finished: true, status: 'failed' }),
      }),
    );
    const flights = stepByKey(run, 'flights')!;
    expect(flights.status).toBe('failed');
    expect(flights.warnings[0]).toMatch(/stopped before/i);
  });

  it('uses the further-along source when stream and record disagree', () => {
    const tasks = tripTasks().slice(0, 2); // record already has intake and flights done
    const run = buildRun(inputs({ tasks, stream: snapshot(withPhases({ 1: { phase: 'success' }, 2: { phase: 'running' } })) }));
    expect(stepByKey(run, 'flights')!.status).toBe('done');
    // and the result comes from the record
    expect(stepByKey(run, 'flights')!.result?.summary).toMatch(/Found 1 outbound/);
  });

  it('parks the booking step on a pending approval', () => {
    const run = buildRun(
      inputs({
        approvalPending: true,
        stream: snapshot(
          withPhases({ 1: { phase: 'success' }, 2: { phase: 'success' }, 3: { phase: 'success' }, 4: { phase: 'success' }, 5: { phase: 'success' }, 6: { phase: 'running' } }),
        ),
      }),
    );
    expect(run.awaitingApproval).toBe(true);
    expect(stepByKey(run, 'booking')!.awaitingApproval).toBe(true);
    expect(run.headline).toBe('Waiting for your approval to book');
  });

  it('carries no token or model-call counts, whatever the stream or record reports', () => {
    const run = buildRun(
      inputs({
        // An old response might still carry usage figures; the view must ignore them.
        workflow: workflow({ totals: { total_tokens: 100, calls: 3 } as never }),
        stream: snapshot(PENDING_LIST),
      }),
    );
    expect('tokens' in run).toBe(false);
    expect('llmCalls' in run).toBe(false);
  });
});

describe('buildRun: a finished record', () => {
  it('maps the persisted fixture to eight done steps with real durations', () => {
    const tasks = tripTasks().map((t, i) => ({
      ...t,
      started_at: at(i * 5),
      finished_at: at(i * 5 + 3),
    })) as WorkflowTask[];
    const run = buildRun(inputs({ workflow: workflow({ status: 'completed', finished_at: at(70), created_at: at(0) }), tasks }));
    expect(run.steps.map((s) => s.status)).toEqual([
      'done', 'done', 'done', 'done', 'done', 'done', 'done', 'done',
    ]);
    expect(stepByKey(run, 'flights')!.durationMs).toBe(3000);
    expect(run.resolved).toBe(8);
    expect(run.current).toBe(8);
    expect(elapsedMs(run, T0 + 999_999)).toBe(70_000);
  });

  it('flags a partial booking and a skipped one without calling them done', () => {
    const tasks = tripTasks();
    const booking = tasks.find((t) => t.agent === 'booking_agent')!;
    (booking.result!.data as { status: string }).status = 'partial';
    let run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks }));
    expect(stepByKey(run, 'booking')!.status).toBe('warning');

    (booking.result!.data as { status: string }).status = 'skipped';
    run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks }));
    expect(stepByKey(run, 'booking')!.status).toBe('skipped');
  });

  it('does not flag the routine sandbox-placeholder warning, but flags a real one', () => {
    const tasks = tripTasks();
    const booking = tasks.find((t) => t.agent === 'booking_agent')!;
    booking.result!.warnings = ['Date of birth and phone number for Demo User are sandbox placeholders.'];
    let run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks }));
    expect(stepByKey(run, 'booking')!.status).toBe('done');

    const flights = tasks.find((t) => t.agent === 'flight_agent')!;
    flights.result!.warnings = ['Return flights could not be priced.'];
    run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks }));
    expect(stepByKey(run, 'flights')!.status).toBe('warning');
  });

  it('warns on verification when a check failed', () => {
    const tasks = tripTasks();
    const verification = tasks.find((t) => t.agent === 'verification_agent')!;
    (verification.result!.data as { checks: Record<string, boolean> }).checks.all_claims_cited = false;
    const run = buildRun(inputs({ workflow: workflow({ status: 'completed_with_warnings' }), tasks }));
    expect(stepByKey(run, 'verification')!.status).toBe('warning');
    expect(findingsFor(stepByKey(run, 'verification')!).checks.some((c) => !c.ok)).toBe(true);
  });
});

describe('buildRun: review before booking', () => {
  function pendingRecord() {
    const tasks = tripTasks();
    const booking = tasks.find((t) => t.task_id === 6)!;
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
    return tasks;
  }

  it('a booking that returns "pending" reads "Waiting for your go-ahead", not skipped', () => {
    const run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks: pendingRecord() }));
    const booking = stepByKey(run, 'booking')!;
    expect(booking.status).toBe('held');
    expect(booking.status).not.toBe('skipped');
    // The run itself finished well: every other step is done and the headline says what is left.
    expect(run.steps.filter((s) => s.def.key !== 'booking').every((s) => s.status === 'done')).toBe(true);
    expect(run.headline).toBe('Your trip is planned, not booked yet');
  });

  it('says what is waiting in the step\'s own findings', () => {
    const run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks: pendingRecord() }));
    const found = findingsFor(stepByKey(run, 'booking')!);
    expect(found.facts).toContainEqual({ label: 'Outcome', value: 'not booked yet' });
    expect(found.notes).toContain('Nothing is booked until you press Book.');
    expect(found.notes).not.toContain('Sandbox booking: no money moved.');
    expect(found.tools.map((t) => t.status)).toEqual(['pending', 'pending']);
  });

  it('a booking the traveller started is running, even though the run is over', () => {
    const tasks = pendingRecord();
    const booking = tasks.find((t) => t.task_id === 6)!;
    booking.status = 'running';
    booking.result = null;
    const run = buildRun(
      inputs({ workflow: workflow({ status: 'completed', booking_status: 'booking' }), tasks }),
    );
    expect(stepByKey(run, 'booking')!.status).toBe('running');
    expect(run.terminal).toBe(true);
  });

  it('a stale stream that still remembers the booking as done does not hide the running booking', () => {
    const tasks = pendingRecord();
    const booking = tasks.find((t) => t.task_id === 6)!;
    booking.status = 'running';
    booking.result = null;
    const run = buildRun(
      inputs({
        workflow: workflow({ status: 'completed', booking_status: 'booking' }),
        tasks,
        stream: snapshot(withPhases({ 6: { phase: 'success' } }), { finished: true, status: 'completed' }),
      }),
    );
    expect(stepByKey(run, 'booking')!.status).toBe('running');
  });

  it('a record that never reached booking still skips it (a run that failed earlier)', () => {
    const run = buildRun(inputs({ workflow: workflow({ status: 'failed' }), tasks: [] }));
    expect(stepByKey(run, 'booking')!.status).toBe('skipped');
  });
});

describe('findingsFor', () => {
  const run = buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks: tripTasks() }));

  it('counts what flights, hotels and places found', () => {
    const flights = findingsFor(stepByKey(run, 'flights')!);
    expect(flights.facts).toContainEqual({ label: 'Outbound found', value: '1' });
    expect(flights.facts).toContainEqual({ label: 'Return found', value: '1' });
    expect(flights.sources).toBe(1);
    expect(flights.claims).toBe(1);
    expect(findingsFor(stepByKey(run, 'hotels')!).facts).toContainEqual({ label: 'Hotels found', value: '1' });
    expect(findingsFor(stepByKey(run, 'places')!).facts).toContainEqual({ label: 'Places to eat', value: '1' });
  });

  it('lists what was booked and the idempotency note', () => {
    const booking = findingsFor(stepByKey(run, 'booking')!);
    expect(booking.tools.map((t) => t.name)).toEqual(['Flight booking', 'Hotel booking']);
    expect(booking.tools[0].detail).toMatch(/SBX7QK/);
    expect(booking.idempotency).toMatch(/never retries/);
  });

  it('shows only what the itinerary produced: days, chosen flight and hotel, budget status', () => {
    const itinerary = findingsFor(stepByKey(run, 'itinerary')!);
    const labels = itinerary.facts.map((f) => f.label);
    expect(labels).toEqual(expect.arrayContaining(['Days planned', 'Chosen flight', 'Chosen hotel', 'Planned spend']));
    expect(labels.some((l) => l === 'Left over' || l === 'Over budget by')).toBe(true);
    // No mention of how the days were arranged.
    expect(JSON.stringify(itinerary)).not.toMatch(/\b(model|standard rule|AI)\b/i);
  });

  it('copes with a step that produced no payload', () => {
    const empty = buildRun(inputs());
    const found = findingsFor(stepByKey(empty, 'flights')!);
    expect(found.facts).toEqual([]);
    expect(found.tools).toEqual([]);
  });
});

describe('buildRun: the generic engine', () => {
  it('draws one step per task for an older, non-trip run', () => {
    const generic = workflow({
      status: 'completed',
      plan: {
        goal: 'g',
        tasks: [
          { task_id: 1, description: 'Research prices', assigned_agent: 'research_agent', priority: 1, depends_on: [], criticality: 'critical', calculation_expression: null, timeout_seconds: 60, max_retries: 1 },
          { task_id: 2, description: 'Write it up', assigned_agent: 'response_agent', priority: 2, depends_on: [1], criticality: 'critical', calculation_expression: null, timeout_seconds: 60, max_retries: 1 },
        ],
      },
    });
    const tasks = [
      { task_id: 1, agent: 'research_agent', status: 'success', result: { status: 'success', summary: 'ok', claims: [], sources: [], warnings: [], raw_ref: null, data: null } },
      { task_id: 2, agent: 'response_agent', status: 'success', result: null },
    ] as WorkflowTask[];
    const run = buildRun(inputs({ workflow: generic, tasks }));
    expect(run.total).toBe(2);
    expect(run.steps.map((s) => s.def.title)).toEqual(['Research', 'Answer']);
    expect(run.steps.every((s) => s.status === 'done')).toBe(true);
  });
});

describe('time helpers', () => {
  it('reads a zone-less server timestamp as UTC', () => {
    expect(parseTs('2026-11-15T09:00:00')).toBe(Date.parse('2026-11-15T09:00:00Z'));
    expect(parseTs('2026-11-15T09:00:00+00:00')).toBe(Date.parse('2026-11-15T09:00:00Z'));
    expect(parseTs(null)).toBeNull();
    expect(parseTs('nonsense')).toBeNull();
  });

  it('formats clocks and spans', () => {
    expect(formatClockElapsed(37_400)).toBe('0:37');
    expect(formatClockElapsed(72_000)).toBe('1:12');
    expect(formatClockElapsed(-5)).toBe('0:00');
    expect(formatSpan(3)).toBe('under 0.1s');
    expect(formatSpan(3200)).toBe('3.2s');
    expect(formatSpan(37_000)).toBe('37s');
    expect(formatSpan(72_000)).toBe('1m 12s');
    expect(formatSpan(120_000)).toBe('2m');
  });

  it('classifies statuses', () => {
    expect(isTerminalStatus('running')).toBe(false);
    expect(isTerminalStatus('cancelled')).toBe(true);
    expect(isFinishedWell('completed_with_errors')).toBe(true);
    expect(isFinishedWell('failed')).toBe(false);
  });
});

describe('event log', () => {
  it('lists newest first with plain lines', () => {
    const run = buildRun(inputs());
    const lines = buildLog(
      [
        ev(1, 'workflow_started', 0),
        ev(2, 'task_started', 1, { task_id: 2, agent: 'flight_agent', attempt: 2 }),
        ev(3, 'task_completed', 4, { task_id: 2, agent: 'flight_agent', summary: 'Found 5 flights.', warnings: [] }),
        ev(4, 'workflow_finished', 5, { status: 'completed' }),
      ],
      run,
    );
    expect(lines.map((l) => l.seq)).toEqual([4, 3, 2, 1]);
    expect(lines[0].text).toBe('Run completed');
    expect(lines[1].text).toBe('Flights done: Found 5 flights.');
    expect(lines[2].text).toBe('Flights started (attempt 2)');
    expect(lines[1].tone).toBe('success');
  });

  it('ignores llm_call events if they arrive', () => {
    const run = buildRun(inputs());
    const lines = buildLog(
      [
        ev(1, 'workflow_started', 0),
        ev(2, 'llm_call', 1, { totals: { total_tokens: 1234 } }),
        ev(3, 'task_started', 2, { task_id: 1, agent: 'intake_agent', attempt: 1 }),
      ],
      run,
    );
    expect(lines.map((l) => l.type)).toEqual(['task_started', 'workflow_started']);
    expect(lines.some((l) => /token|model call/i.test(l.text))).toBe(false);
  });

  it('uses the checklist wording for each step', () => {
    const run = buildRun(inputs());
    expect(run.steps.map((s) => s.def.purpose)).toEqual([
      'Checking dates and travellers',
      'Finding flights',
      'Comparing hotels',
      'Finding places to eat and see',
      'Building your itinerary',
      'Booking your flight and hotel in the sandbox',
      'Double-checking everything',
      'Writing your trip summary',
    ]);
  });
});

describe('summaries as the real backend writes them', () => {
  const REPORT = '# Delhi \u2192 Goa: 5-day trip\n\n## Summary\n- **Trip:** Delhi to Goa, 20 Dec 2026 to 24 Dec 2026 (4 nights)';
  const SOURCES = [
    { source_number: 201, title: 'Google Flights', url: 'https://example.com/a' },
    { source_number: 301, title: 'A hotel', url: 'https://example.com/b' },
  ];

  function finished(mutate: (tasks: WorkflowTask[]) => void) {
    const tasks = tripTasks();
    mutate(tasks);
    return buildRun(inputs({ workflow: workflow({ status: 'completed' }), tasks }));
  }

  it('shows one line for the Answer step instead of the whole report', () => {
    const run = finished((tasks) => {
      const response = tasks.find((t) => t.agent === 'response_agent')!;
      response.result!.summary = REPORT;
      response.result!.sources = SOURCES;
    });
    expect(stepByKey(run, 'response')!.summary).toBe('Wrote your trip summary, citing 2 sources.');
  });

  it('describes verification by its checks, and never repeats the backend paragraph', () => {
    const run = finished((tasks) => {
      const verification = tasks.find((t) => t.agent === 'verification_agent')!;
      verification.result!.summary = 'Checked by code, not by a model. Every price is bound to its provider.';
    });
    const step = stepByKey(run, 'verification')!;
    expect(step.summary).toBe('All 3 checks passed.');
    expect(step.summary).not.toMatch(/model/i);

    const partial = finished((tasks) => {
      const verification = tasks.find((t) => t.agent === 'verification_agent')!;
      (verification.result!.data as { checks: Record<string, boolean> }).checks.all_claims_cited = false;
    });
    expect(stepByKey(partial, 'verification')!.summary).toBe('2 of 3 checks passed.');
  });

  it('keeps other summaries to their first line, with dates made readable', () => {
    expect(cleanSummary('intake_agent', 'Delhi \u2192 Goa, 2026-12-20 to 2026-12-24 (4 nights), 2 travellers.')).toBe(
      'Delhi \u2192 Goa, 20 Dec to 24 Dec (4 nights), 2 travellers.',
    );
    expect(cleanSummary('flight_agent', 'Found flights.\nA second line.')).toBe('Found flights.');
    expect(cleanSummary('response_agent', REPORT)).toBeNull();
    expect(cleanSummary('flight_agent', '')).toBeNull();
    expect(friendlyDates('2026-12-20 and 2026-13-99')).toBe('20 Dec and 2026-13-99');
  });

  it('does not flag Places for the "no live forecast" note every distant trip carries', () => {
    const run = finished((tasks) => {
      const places = tasks.find((t) => t.agent === 'places_agent')!;
      places.result!.warnings = ['No live forecast exists that far ahead; showing typical weather from the same dates last year.'];
    });
    expect(stepByKey(run, 'places')!.status).toBe('done');
  });

  it('does flag Booking when one offer failed and another had to be tried', () => {
    const run = finished((tasks) => {
      const booking = tasks.find((t) => t.agent === 'booking_agent')!;
      booking.result!.warnings = [
        'Date of birth and phone number for Demo User are sandbox placeholders.',
        'The Air India offer could not be booked (Flight order failed); trying another offer.',
      ];
    });
    expect(stepByKey(run, 'booking')!.status).toBe('warning');
  });

  it('keeps the Answer step out of the event log as one plain line', () => {
    const run = buildRun(inputs());
    const [line] = buildLog(
      [ev(1, 'task_completed', 1, { task_id: 8, agent: 'response_agent', summary: REPORT, warnings: [] })],
      run,
    );
    expect(line.text).toBe('Answer done');
  });

  it('names the checks in plain words', () => {
    expect(checkLabel('sources_valid')).toBe('Every source is a real web page');
    expect(checkLabel('claimed_actions_have_tool_results')).toBe('Every booking has a record');
    expect(checkLabel('some_new_check')).toBe('Some new check');
  });
});
