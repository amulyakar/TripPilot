import { PageContainer, PageHeader } from '@/app/PageHeader';
import { InsightsView } from '@/features/insights/InsightsView';

/** Insights: what you have planned, where you go and how your budgets hold up. */
export default function AnalyticsPage() {
  return (
    <PageContainer>
      <PageHeader
        eyebrow="Insights"
        title="Your trips in numbers"
        subtitle="How many you book, where you go, how long planning takes and how your budgets hold up."
      />
      <InsightsView />
    </PageContainer>
  );
}
