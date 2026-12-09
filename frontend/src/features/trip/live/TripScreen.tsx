/**
 * The trip page as a pure view of a `TripRunView`: live, finished or failed.
 *
 * It owns no data. TripPage feeds it from the API and DevPreview from a script,
 * so the two can never drift apart. Phases cross-fade, and the same step
 * timeline appears in each: full and alive while the run is going, folded to a
 * one-line "How this was planned" above the results once it is done.
 */

import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { lazy, Suspense, useEffect } from 'react';

import { Card, Skeleton } from '@/ui';

import type { ReviewApi } from '@/features/trip/review/useReviewApi';

import { ApprovalDialog } from './ApprovalDialog';
import { EventLog } from './EventLog';
import { FailedState } from './FailedState';
import { ItineraryPreview } from './ItineraryPreview';
import { RunPanel } from './RunPanel';
import { CollapsedTimeline, StepTimeline } from './StepTimeline';
import { TripHeader } from './TripHeader';
import type { TripActions, TripRunView } from './types';

// The results view carries the map and the report renderer, so it loads on demand.
const loadResults = () => import('@/features/trip/results/TripResults');
const TripResults = lazy(loadResults);

export function ResultsSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading your trip">
      <Skeleton className="h-56 w-full rounded-xl" />
      <div className="grid gap-6 lg:grid-cols-2">
        <Skeleton className="h-64 rounded-lg" />
        <Skeleton className="h-64 rounded-lg" />
      </div>
    </div>
  );
}

interface Props {
  view: TripRunView;
  now: number;
  actions: TripActions;
  /** How the review actions (change, book) reach the server. Left out, the real one is used. */
  reviewApi?: ReviewApi;
}

function LiveView({ view, now, actions }: Props) {
  const { workflow, run, request, events } = view;

  // Warm the results chunk while the run is going, so the hand-over is instant.
  useEffect(() => {
    const handle = window.setTimeout(() => void loadResults().catch(() => undefined), 1500);
    return () => window.clearTimeout(handle);
  }, []);

  return (
    <div className="space-y-6">
      <TripHeader
        workflow={workflow}
        request={request}
        status={run.status}
        awaitingApproval={run.awaitingApproval}
        stoppable
        onCancel={actions.onCancel}
        cancelling={actions.cancelling}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-start">
        <div className="min-w-0 space-y-6">
          <RunPanel run={run} now={now} streamDown={view.streamDown} />
          <Card className="p-5 sm:p-6">
            <h2 className="sr-only">Steps</h2>
            <StepTimeline run={run} now={now} />
          </Card>
        </div>
        <div className="min-w-0 lg:sticky lg:top-20">
          <ItineraryPreview run={run} request={request} />
        </div>
      </div>
      <EventLog events={events} run={run} />
    </div>
  );
}

function FinishedView({ view, now, actions, reviewApi }: Props) {
  const { workflow, tasks, run, alternatives } = view;
  return (
    <div className="space-y-6">
      <CollapsedTimeline run={run} now={now} />
      <Suspense fallback={<ResultsSkeleton />}>
        <TripResults
          workflow={workflow}
          tasks={tasks}
          alternatives={alternatives ?? null}
          onRerun={actions.onRerun}
          rerunning={actions.rerunning}
          reviewApi={reviewApi}
        />
      </Suspense>
    </div>
  );
}

function FailedView({ view, now, actions }: Props) {
  const { workflow, run, request, events } = view;
  return (
    <div className="space-y-6">
      <TripHeader workflow={workflow} request={request} status={run.status} />
      <FailedState workflow={workflow} run={run} onRerun={actions.onRerun} rerunning={actions.rerunning} />
      <Card className="p-5 sm:p-6">
        <h2 className="mb-5 font-display text-lg font-medium text-fg">Where it got to</h2>
        <StepTimeline run={run} now={now} defaultExpanded={run.failedStep ? [run.failedStep.def.key] : []} />
      </Card>
      <EventLog events={events} run={run} />
    </div>
  );
}

export function TripScreen({ view, now, actions, reviewApi }: Props) {
  const reduce = useReducedMotion();
  const { phase } = view;

  return (
    <>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={phase}
          data-phase={phase}
          initial={reduce ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={reduce ? { opacity: 0 } : { opacity: 0, y: -8 }}
          transition={{ duration: reduce ? 0 : 0.28, ease: [0.22, 1, 0.36, 1] }}
        >
          {phase === 'live' ? <LiveView view={view} now={now} actions={actions} /> : null}
          {phase === 'finished' ? <FinishedView view={view} now={now} actions={actions} reviewApi={reviewApi} /> : null}
          {phase === 'failed' ? <FailedView view={view} now={now} actions={actions} /> : null}
        </motion.div>
      </AnimatePresence>
      <ApprovalDialog
        approval={phase === 'live' ? view.approval : null}
        now={now}
        deciding={actions.deciding}
        error={actions.decisionError}
        onDecide={actions.onDecide}
      />
    </>
  );
}
