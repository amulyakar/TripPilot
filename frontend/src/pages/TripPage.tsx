import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';

import { useCancelWorkflow, useRerunWorkflow } from '@/api/hooks';
import { errorMessage } from '@/api/client';
import { PageContainer } from '@/app/PageHeader';
import { TripNotFound, TripSkeleton } from '@/features/trip/live/TripStates';
import { TripScreen } from '@/features/trip/live/TripScreen';
import { isNotFound, useTripRun } from '@/features/trip/live/useTripRun';
import { useNow } from '@/features/trip/live/useNow';
import { ErrorState, toast } from '@/ui';

/**
 * /trips/:id. One page, two phases: the live view while the run is going, then
 * the results. Everything it draws comes from `useTripRun`; this component only
 * wires the actions (stop, retry, approve) and the loading, 404 and error states.
 */
function TripHost({ id }: { id: string }) {
  const navigate = useNavigate();
  const { query, view, live, onDecide, deciding, decisionError } = useTripRun(id);
  const now = useNow(live);
  const cancel = useCancelWorkflow(id);
  const rerun = useRerunWorkflow();

  const request = view?.request ?? null;
  useEffect(() => {
    if (!request) return;
    const previous = document.title;
    document.title = `${request.origin} to ${request.destination} | TripPilot`;
    return () => {
      document.title = previous;
    };
  }, [request]);

  if (!view) {
    if (query.isError) {
      return isNotFound(query.error) ? (
        <TripNotFound />
      ) : (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      );
    }
    return <TripSkeleton />;
  }

  return (
    <TripScreen
      view={view}
      now={now}
      actions={{
        onCancel: () =>
          cancel.mutate(undefined, {
            onSuccess: () => toast.message('Stopping the run'),
            onError: (error) => toast.error(errorMessage(error, 'Could not stop the run. Try again.')),
          }),
        // Between the request and the backend winding down, the run still reads as live.
        cancelling: cancel.isPending || (cancel.isSuccess && live),
        onDecide,
        deciding,
        decisionError,
        onRerun: () =>
          rerun.mutate(id, {
            onSuccess: (newId) => navigate(`/trips/${newId}`),
            onError: (error) => toast.error(errorMessage(error, 'Could not start a new run. Try again.')),
          }),
        rerunning: rerun.isPending,
      }}
    />
  );
}

export default function TripPage() {
  const { id } = useParams<{ id: string }>();
  return <PageContainer>{id ? <TripHost key={id} id={id} /> : <TripNotFound />}</PageContainer>;
}
