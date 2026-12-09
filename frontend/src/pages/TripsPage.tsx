import { Plus } from 'lucide-react';
import { Link } from 'react-router-dom';

import { PageContainer, PageHeader } from '@/app/PageHeader';
import { TripsView } from '@/features/trips/TripsView';
import { Button } from '@/ui';

/** History: every trip as a card, with search, filters, sorting and pages. */
export default function TripsPage() {
  return (
    <PageContainer>
      <PageHeader
        eyebrow="My trips"
        title="Every trip you have planned"
        subtitle="Open one to see the plan and bookings, rerun it, or download the PDF."
        actions={
          <Button asChild variant="primary">
            <Link to="/">
              <Plus aria-hidden className="size-4" />
              Plan a trip
            </Link>
          </Button>
        }
      />
      <TripsView />
    </PageContainer>
  );
}
