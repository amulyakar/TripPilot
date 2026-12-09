/**
 * /_dev/live: the live trip view, driven by a scripted run instead of the API.
 *
 * "Play" runs a whole trip in about 20 seconds (a flight search that times out and
 * retries, three steps in parallel, an approval, a finished trip). The other
 * options freeze the same script on one state so it can be looked at, screenshot
 * and tested: running, a retry, waiting for approval, failed, stopped, finished.
 * Nothing here calls the backend or spends API quota.
 */

import { RotateCcw } from 'lucide-react';
import { useCallback, useMemo, useRef, useState } from 'react';

import { parseTripRequest } from '@/api/travel';
import { PageContainer } from '@/app/PageHeader';
import { Badge, Button, Card, SegmentedControl, Switch, ThemeToggle } from '@/ui';

import type { ReviewApi } from '@/features/trip/review/useReviewApi';

import { buildRun } from './model';
import {
  APPROVAL_AT,
  AUTO_APPROVE_AFTER,
  SIM_REQUEST,
  scriptFor,
  snapshotAt,
  type Decision,
  type ScenarioKind,
} from './simulation';
import { formatClockElapsed } from './time';
import { TripScreen } from './TripScreen';
import type { TripActions, TripRunView } from './types';
import { useNow } from './useNow';
import { phaseOf } from './useTripRun';

type Mode = 'play' | 'running' | 'retrying' | 'approval' | 'failed' | 'stopped' | 'finished' | 'review';

interface ModeConfig {
  label: string;
  kind: ScenarioKind;
  /** Simulated second to freeze on; null plays in real time. */
  at: number | null;
  decision?: Decision;
}

/** Past the end of every script: the final state. */
const END = 99;

const MODES: Record<Mode, ModeConfig> = {
  play: { label: 'Play', kind: 'success', at: null },
  running: { label: 'Running', kind: 'success', at: 6.4 },
  retrying: { label: 'Retrying', kind: 'success', at: 4.9 },
  approval: { label: 'Approval', kind: 'success', at: 13.6 },
  failed: { label: 'Failed', kind: 'failure', at: END },
  stopped: { label: 'Stopped', kind: 'cancelled', at: END },
  finished: { label: 'Finished', kind: 'success', at: END, decision: { at: APPROVAL_AT + 0.2, approved: true } },
  // Review before booking: the run ends with the booking waiting for the traveller to press Book.
  review: { label: 'Not booked', kind: 'review', at: END },
};

/** The preview has no server, so it says so when Change or Book is pressed (`/_dev/results` plays those out). */
const PREVIEW_REVIEW_API: ReviewApi = {
  select: () => Promise.reject(new Error('This preview has no server to change the plan. Try /_dev/results.')),
  book: () => Promise.reject(new Error('This preview has no server to book with. Try /_dev/results.')),
};

const OPTIONS = (Object.keys(MODES) as Mode[]).map((value) => ({ value, label: MODES[value].label }));

export default function DevPreview() {
  const [mode, setMode] = useState<Mode>('play');
  const [autoApprove, setAutoApprove] = useState(true);
  const [decision, setDecision] = useState<Decision | null>(null);
  // Real time of the start of the current showing; reset by Replay and by changing mode.
  const [startedAt, setStartedAt] = useState(() => Date.now());

  const config = MODES[mode];
  const playing = config.at === null;
  const now = useNow(true, playing ? 250 : 1000);

  // Second zero of the script, chosen so a frozen state sits at its own second while the clock keeps ticking.
  const base = startedAt - (config.at ?? 0) * 1000;
  const t = config.at ?? Math.max(0, (now - base) / 1000);

  const effective: Decision | null =
    config.decision ?? decision ?? (playing && autoApprove ? { at: APPROVAL_AT + AUTO_APPROVE_AFTER, approved: true } : null);
  const decisionAt = effective?.at;
  const decisionApproved = effective?.approved;
  const script = useMemo(
    () => scriptFor(config.kind, decisionAt === undefined ? null : { at: decisionAt, approved: decisionApproved ?? true }),
    [config.kind, decisionAt, decisionApproved],
  );

  const snap = useMemo(() => snapshotAt(script, t, base), [script, t, base]);

  const view: TripRunView = useMemo(() => {
    const run = buildRun({
      workflow: snap.workflow,
      tasks: snap.tasks,
      events: snap.events,
      stream: null,
      approvalPending: snap.approval !== null,
    });
    return {
      workflow: snap.workflow,
      tasks: snap.tasks,
      events: snap.events,
      run,
      alternatives: snap.alternatives,
      phase: phaseOf(snap.workflow.status),
      approval: snap.approval,
      request: parseTripRequest(SIM_REQUEST),
    };
  }, [snap]);

  const tRef = useRef(t);
  tRef.current = t;

  const restart = useCallback((next: Mode) => {
    setMode(next);
    setDecision(null);
    setStartedAt(Date.now());
  }, []);

  const actions: TripActions = {
    onCancel: () => restart('stopped'),
    cancelling: false,
    onDecide: (_requestId, approved) => setDecision({ at: Math.max(APPROVAL_AT, tRef.current), approved }),
    deciding: false,
    decisionError: null,
    onRerun: () => restart('play'),
    rerunning: false,
  };

  return (
    <PageContainer>
      <Card className="glass z-30 mb-8 md:sticky md:top-3 flex flex-wrap items-center gap-x-4 gap-y-3 rounded-xl px-4 py-3">
        <div className="min-w-0">
          <p className="font-display text-lg leading-tight text-fg">Live trip preview</p>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-[13px] text-fg-3">
            <Badge tone="info" variant="soft">
              Simulated, no API calls
            </Badge>
            <span className="tabular font-mono">
              {playing ? `Playing, ${formatClockElapsed(t * 1000)}` : t >= END ? 'Final state' : `Frozen at ${t.toFixed(1)} s`}
            </span>
          </p>
        </div>

        <div className="no-scrollbar -mx-1 max-w-full overflow-x-auto px-1">
          <SegmentedControl<Mode> aria-label="Preview state" value={mode} onValueChange={restart} options={OPTIONS} size="sm" />
        </div>

        <div className="ml-auto flex items-center gap-3">
          <label className="flex items-center gap-2 text-[13px] text-fg-2">
            <Switch checked={autoApprove} onCheckedChange={setAutoApprove} aria-label="Approve the booking automatically" />
            <span className="hidden sm:inline">Auto-approve after {AUTO_APPROVE_AFTER} s</span>
            <span className="sm:hidden">Auto-approve</span>
          </label>
          <Button variant="outline" size="sm" leftIcon={RotateCcw} onClick={() => restart(playing ? 'play' : mode)}>
            {playing ? 'Replay' : 'Restart'}
          </Button>
          <ThemeToggle />
        </div>
      </Card>

      <TripScreen view={view} now={now} actions={actions} reviewApi={PREVIEW_REVIEW_API} />
    </PageContainer>
  );
}
