/**
 * The system-status facts in plain words. Each setting is described by what it
 * means for the person using the app, not by its variable name.
 */

import type { Readiness } from './useReadiness';

export type FactState = 'good' | 'warn' | 'info';

export interface Fact {
  id: 'database' | 'sandbox' | 'autobook' | 'booking';
  title: string;
  /** The short answer, shown as a badge. */
  value: string;
  state: FactState;
  /** One or two plain sentences. */
  explanation: string;
}

export function describeFacts(r: Readiness): Fact[] {
  return [
    {
      id: 'database',
      title: 'Database',
      value: r.mongodb ? 'Connected' : 'Not reachable',
      state: r.mongodb ? 'good' : 'warn',
      explanation: r.mongodb
        ? 'Your trips, history and settings are saved.'
        : 'Nothing can be saved or loaded until the database is back.',
    },
    {
      id: 'sandbox',
      title: 'Sandbox only',
      value: r.sandbox_only ? 'On' : 'Off',
      state: r.sandbox_only ? 'good' : 'warn',
      explanation: r.sandbox_only
        ? 'Booking refuses any key that is not a test key, so no real money can move.'
        : 'Live keys are allowed. A booking made now could be charged for real.',
    },
    {
      id: 'autobook',
      title: 'Auto-book',
      value: r.auto_book ? 'On' : 'Off',
      state: 'info',
      explanation: r.auto_book
        ? 'When a plan fits your budget, TripPilot books the flight and hotel by itself.'
        : 'TripPilot asks you to approve each booking first, and turns it down if you do not answer within five minutes.',
    },
    {
      id: 'booking',
      title: 'Booking available',
      value: r.booking_available ? 'Yes' : 'No',
      state: r.booking_available ? 'good' : 'warn',
      explanation: r.booking_available
        ? 'Both booking providers are set up and their keys pass the sandbox rule.'
        : 'A booking provider is missing, or its key does not pass the sandbox rule. Trips are still planned, just not booked.',
    },
  ];
}

export interface ProviderInfo {
  key: string;
  name: string;
  role: string;
  /** What happens when it is not set up. */
  whenMissing: string;
  /** Not needed for trips, so a missing key is not a problem. */
  optional?: boolean;
}

export const PROVIDERS: ProviderInfo[] = [
  {
    key: 'serpapi',
    name: 'Google Flights (SerpApi)',
    role: 'Real flight prices',
    whenMissing: 'Trips are planned without flights.',
  },
  {
    key: 'duffel',
    name: 'Duffel',
    role: 'Flight booking, in test mode',
    whenMissing: 'Flights cannot be booked.',
  },
  {
    key: 'liteapi',
    name: 'LiteAPI',
    role: 'Hotel search and booking, in test mode',
    whenMissing: 'Trips are planned without a hotel, and cannot be booked.',
  },
  {
    key: 'geoapify',
    name: 'Geoapify',
    role: 'Restaurants and sights',
    whenMissing: 'Days are planned with less detail.',
  },
];

export function configuredCount(providers: Record<string, boolean>): { on: number; total: number } {
  const needed = PROVIDERS.filter((p) => !p.optional);
  return { on: needed.filter((p) => providers[p.key]).length, total: needed.length };
}
