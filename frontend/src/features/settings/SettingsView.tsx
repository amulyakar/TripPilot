import { AppearanceCard } from './AppearanceCard';
import { PasswordCard } from './PasswordCard';
import { ProfileCard } from './ProfileCard';
import { SessionsCard } from './SessionsCard';
import { SystemStatusCard } from './SystemStatusCard';
import { TravelProfileCard } from './TravelProfileCard';

/**
 * Settings, as a two-column bento: who you are and how it looks on top, your
 * travel defaults and devices on the left, the password and the system on the
 * right. Cards that depend on newer server endpoints hide or quiet down on
 * their own, so the grid never shows an error for a missing feature.
 */
export function SettingsView() {
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <div className="space-y-5">
        <ProfileCard />
        <TravelProfileCard />
        <SessionsCard />
      </div>
      <div className="space-y-5">
        <AppearanceCard />
        <PasswordCard />
        <SystemStatusCard />
      </div>
    </div>
  );
}
