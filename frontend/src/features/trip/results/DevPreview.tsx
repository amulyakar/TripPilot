import { useCallback, useEffect, useMemo, useRef, useState, type JSX } from 'react';

import { Chip, ThemeToggle } from '@/ui';

import type { ReviewApi } from '../review/useReviewApi';
import { SCENARIOS, buildScenario, type ScenarioData, type ScenarioId } from './devFixtures';
import { applySelection, bookingInProgress, selectionOf, settledTrip } from './reviewFixtures';
import TripResults from './TripResults';

function scenarioFromUrl(): ScenarioId {
  try {
    const id = new URLSearchParams(window.location.search).get('scenario');
    if (id && SCENARIOS.some((s) => s.id === id)) return id as ScenarioId;
  } catch {
    // No window.location (it always exists in a browser); fall through.
  }
  return 'success';
}

/**
 * `/_dev/results`: the finished-trip page rendered from fixtures, with a bar to
 * switch scenarios. For looking at every degraded state without spending API
 * quota, and for screenshots. `?scenario=over-budget` picks one directly.
 */
export default function DevPreview(): JSX.Element {
  const [id, setId] = useState<ScenarioId>(scenarioFromUrl);
  const [rerunning, setRerunning] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const base = useMemo(() => buildScenario(id), [id]);
  // What the traveller did on this scenario (changed a flight, pressed Book): the server's job, played here.
  const [played, setPlayed] = useState<{ id: ScenarioId; data: ScenarioData } | null>(null);
  const data = played && played.id === id ? played.data : base;
  const dataRef = useRef(data);
  dataRef.current = data;
  const scenario = SCENARIOS.find((s) => s.id === id) ?? SCENARIOS[0];

  useEffect(() => () => clearTimeout(timer.current), []);

  const reviewApi = useMemo<ReviewApi>(
    () => ({
      async select(change) {
        await new Promise((resolve) => setTimeout(resolve, 300));
        setPlayed({ id, data: applySelection(dataRef.current, change) });
      },
      async book() {
        await new Promise((resolve) => setTimeout(resolve, 300));
        const selection = dataRef.current.alternatives ? selectionOf(dataRef.current.alternatives) : undefined;
        setPlayed({ id, data: bookingInProgress(selection) });
        // The booking "finishes" a few seconds later, like the sandboxes do.
        timer.current = setTimeout(() => setPlayed({ id, data: settledTrip(selection, 'booked') }), 3500);
      },
    }),
    [id],
  );

  const choose = useCallback((next: ScenarioId) => {
    setId(next);
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('scenario', next);
      window.history.replaceState(null, '', url);
    } catch {
      // The address bar is a nicety.
    }
  }, []);

  const rerun = useCallback(() => {
    setRerunning(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setRerunning(false), 1600);
  }, []);

  return (
    <div className="min-h-screen bg-bg text-fg" data-testid="dev-preview">
      <div className="glass sticky top-0 z-40 border-x-0 border-t-0">
        <div className="mx-auto flex max-w-[1280px] flex-col gap-2 px-4 py-3 sm:px-8">
          <div className="flex items-center gap-3">
            <p className="shrink-0 font-mono text-2xs uppercase tracking-[0.16em] text-fg-3">Dev preview · results</p>
            <div
              role="group"
              aria-label="Scenario"
              className="no-scrollbar flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto py-1"
            >
              {SCENARIOS.map((s) => (
                <Chip key={s.id} selected={s.id === id} onSelectedChange={() => choose(s.id)} className="shrink-0">
                  {s.label}
                </Chip>
              ))}
            </div>
            <ThemeToggle />
          </div>
          <p className="text-xs text-fg-3" data-testid="scenario-description">
            {scenario.description}
          </p>
        </div>
      </div>

      <main className="mx-auto w-full max-w-[1280px] px-4 py-6 sm:px-8 sm:py-8">
        {/* `key` remounts the page per scenario so no tab, pin or open panel leaks between them. */}
        <TripResults
          key={id}
          workflow={data.workflow}
          tasks={data.tasks}
          alternatives={data.alternatives ?? null}
          onRerun={rerun}
          rerunning={rerunning}
          reviewApi={reviewApi}
        />
      </main>
    </div>
  );
}
