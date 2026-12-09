import { ChartNoAxesColumn, Plane, Settings, ShieldCheck, Ticket, Workflow, type LucideIcon } from 'lucide-react';

import type { Role } from '@/api/types';

export interface NavItem {
  to: string;
  label: string;
  /** A short label for the phone tab bar. */
  short: string;
  icon: LucideIcon;
  /** Match the path exactly (only the Plan home). */
  end?: boolean;
  adminOnly?: boolean;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: '/', label: 'Plan', short: 'Plan', icon: Plane, end: true },
  { to: '/trips', label: 'My trips', short: 'Trips', icon: Ticket },
  { to: '/how-it-works', label: 'How it works', short: 'How', icon: Workflow },
  { to: '/insights', label: 'Insights', short: 'Insights', icon: ChartNoAxesColumn },
  { to: '/settings', label: 'Settings', short: 'Settings', icon: Settings },
  { to: '/admin', label: 'Admin', short: 'Admin', icon: ShieldCheck, adminOnly: true },
];

export function navFor(role: Role | undefined): NavItem[] {
  return NAV_ITEMS.filter((item) => !item.adminOnly || role === 'admin');
}

/** The section name for a path, for the top bar when a page sets no title of its own. */
export function titleForPath(pathname: string): string {
  const match = [...NAV_ITEMS]
    .sort((a, b) => b.to.length - a.to.length)
    .find((item) => (item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(`${item.to}/`)));
  return match?.label ?? 'TripPilot';
}
