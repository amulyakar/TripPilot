import { PageContainer, PageHeader } from '@/app/PageHeader';
import { SettingsView } from '@/features/settings/SettingsView';

/** Settings: your profile, travel defaults, devices, password, theme and the system's status. */
export default function SettingsPage() {
  return (
    <PageContainer>
      <PageHeader
        eyebrow="Settings"
        title="Your account"
        subtitle="Travel defaults, signed-in devices, your password and how TripPilot looks."
      />
      <SettingsView />
    </PageContainer>
  );
}
