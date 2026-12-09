import { PageContainer, PageHeader } from '@/app/PageHeader';
import { AgentsView } from '@/features/agents/AgentsView';

/** How it works: the eight-step pipeline, the partners behind it and the safety rules. Built to be presented. */
export default function AgentsPage() {
  return (
    <PageContainer>
      <PageHeader
        eyebrow="Under the hood"
        title="How TripPilot plans a trip"
        subtitle="Eight steps, run in order. Prices come from real providers, the maths is done in code, and nothing is booked that the rules do not allow."
      />
      <AgentsView />
    </PageContainer>
  );
}
