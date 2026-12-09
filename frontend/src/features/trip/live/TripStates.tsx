/** The in-between screens of the trip page: loading, and "no such trip". */

import { Compass } from 'lucide-react';
import { Link } from 'react-router-dom';

import { Button, Card, EmptyState, Skeleton } from '@/ui';

/** Shaped like the live view, so the page does not jump when the data arrives. */
export function TripSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading your trip" role="status">
      <div className="space-y-3">
        <Skeleton className="h-3 w-12" />
        <Skeleton className="h-12 w-3/4 max-w-xl" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <div className="space-y-6">
          <Skeleton className="h-36 w-full rounded-xl" />
          <Card className="space-y-6 p-6">
            {Array.from({ length: 6 }, (_, i) => (
              <div key={i} className="flex gap-4">
                <Skeleton className="h-10 w-10 shrink-0 rounded-full" />
                <div className="flex-1 space-y-2 pt-1">
                  <Skeleton className="h-5 w-40" />
                  <Skeleton className="h-4 w-2/3" />
                </div>
              </div>
            ))}
          </Card>
        </div>
        <Skeleton className="h-[34rem] w-full rounded-xl" />
      </div>
      <span className="sr-only">Loading your trip</span>
    </div>
  );
}

/** The backend answers 404 for a trip that is someone else's too, so this never says which. */
export function TripNotFound() {
  return (
    <div className="mx-auto max-w-xl py-10" data-testid="trip-not-found">
      <EmptyState
        icon={Compass}
        title="We can't find that trip"
        description="It may have been deleted, or it belongs to another account. Check the link, or start a new one."
        action={
          <div className="flex flex-wrap justify-center gap-3">
            <Button asChild variant="primary">
              <Link to="/">Plan a trip</Link>
            </Button>
            <Button asChild variant="outline">
              <Link to="/trips">My trips</Link>
            </Button>
          </div>
        }
      />
    </div>
  );
}
