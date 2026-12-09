/**
 * The eight steps of a trip run, as the timeline names them.
 *
 * The plan is fixed (docs/TRAVEL_CONTRACT.md section 1), so this table is the
 * single place that says what each step is called, what it is for and which
 * ones run side by side. Steps are matched to the backend's tasks by the
 * `assigned_agent` name, never by position, so a reordered plan still lines up.
 */

import {
  BedDouble,
  CalendarRange,
  ClipboardList,
  Cog,
  FileText,
  MapPinned,
  Plane,
  ShieldCheck,
  TicketCheck,
  type LucideIcon,
} from 'lucide-react';

import type { AgentName } from '@/api/types';

export type StepKey =
  | 'intake'
  | 'flights'
  | 'hotels'
  | 'places'
  | 'itinerary'
  | 'booking'
  | 'verification'
  | 'response';

export interface StepDef {
  key: string;
  /** 1-based position in the timeline. */
  number: number;
  agent: string;
  title: string;
  /** A shorter name for tight spots (the progress legend). */
  short?: string;
  /** One line, as a travel agent's checklist would put it: what this step is doing. */
  purpose: string;
  /** The same, as a lower-case phrase for the headline while it runs. */
  activity: string;
  /** Names of the steps it waits on, for the "Waits for ..." hint. */
  waitsFor: string[];
  /** Runs side by side with its siblings in the same group. */
  group?: 'parallel';
  icon: LucideIcon;
}

export const TRIP_STEPS: StepDef[] = [
  {
    key: 'intake',
    number: 1,
    agent: 'intake_agent',
    title: 'Intake',
    purpose: 'Checking dates and travellers',
    activity: 'checking dates and travellers',
    waitsFor: [],
    icon: ClipboardList,
  },
  {
    key: 'flights',
    number: 2,
    agent: 'flight_agent',
    title: 'Flights',
    purpose: 'Finding flights',
    activity: 'finding flights',
    waitsFor: ['Intake'],
    group: 'parallel',
    icon: Plane,
  },
  {
    key: 'hotels',
    number: 3,
    agent: 'hotel_agent',
    title: 'Hotels',
    purpose: 'Comparing hotels',
    activity: 'comparing hotels',
    waitsFor: ['Intake'],
    group: 'parallel',
    icon: BedDouble,
  },
  {
    key: 'places',
    number: 4,
    agent: 'places_agent',
    title: 'Places',
    purpose: 'Finding places to eat and see',
    activity: 'finding places to eat and see',
    waitsFor: ['Intake'],
    group: 'parallel',
    icon: MapPinned,
  },
  {
    key: 'itinerary',
    number: 5,
    agent: 'itinerary_agent',
    title: 'Itinerary',
    purpose: 'Building your itinerary',
    activity: 'building your itinerary',
    waitsFor: ['Flights', 'Hotels', 'Places'],
    icon: CalendarRange,
  },
  {
    key: 'booking',
    number: 6,
    agent: 'booking_agent',
    title: 'Booking',
    purpose: 'Booking your flight and hotel in the sandbox',
    activity: 'booking your flight and hotel',
    waitsFor: ['Itinerary'],
    icon: TicketCheck,
  },
  {
    key: 'verification',
    number: 7,
    agent: 'verification_agent',
    title: 'Verification',
    short: 'Verify',
    purpose: 'Double-checking everything',
    activity: 'double-checking everything',
    waitsFor: ['Booking'],
    icon: ShieldCheck,
  },
  {
    key: 'response',
    number: 8,
    agent: 'response_agent',
    title: 'Answer',
    purpose: 'Writing your trip summary',
    activity: 'writing your trip summary',
    waitsFor: ['Verification'],
    icon: FileText,
  },
];

export const TRIP_AGENT_NAMES = new Set<string>(TRIP_STEPS.map((s) => s.agent));

/** Agents that only the trip pipeline has; the generic engine never emits them. */
const TRIP_ONLY: AgentName[] = [
  'intake_agent',
  'flight_agent',
  'hotel_agent',
  'places_agent',
  'itinerary_agent',
  'booking_agent',
];

export function isTripOnlyAgent(agent: string): boolean {
  return (TRIP_ONLY as string[]).includes(agent);
}

const GENERIC_TITLES: Record<string, { title: string; activity: string; icon: LucideIcon }> = {
  research_agent: { title: 'Research', activity: 'researching', icon: FileText },
  analysis_agent: { title: 'Analysis', activity: 'analysing', icon: Cog },
  execution_agent: { title: 'Actions', activity: 'running actions', icon: Cog },
  verification_agent: { title: 'Verification', activity: 'double-checking everything', icon: ShieldCheck },
  response_agent: { title: 'Answer', activity: 'writing your summary', icon: FileText },
};

/** A step for a task from the generic engine (an older, non-trip run). */
export function genericStep(agent: string, description: string, number: number): StepDef {
  const known = GENERIC_TITLES[agent];
  return {
    key: `${agent}:${number}`,
    number,
    agent,
    title: known?.title ?? description.slice(0, 24) ?? agent,
    purpose: description || 'Runs one part of the plan.',
    activity: known?.activity ?? 'working',
    waitsFor: [],
    icon: known?.icon ?? Cog,
  };
}

/** Looks up a trip step by agent name. */
export function tripStepForAgent(agent: string): StepDef | undefined {
  return TRIP_STEPS.find((s) => s.agent === agent);
}
