/**
 * The three travel styles, as the composer and the trip pages name them.
 *
 * The words are the product's promise about how a flight and a hotel get picked,
 * so they are written once, here, and the cards, the chips and the tests all read
 * them from this table.
 */

import { Gem, PiggyBank, Scale, type LucideIcon } from 'lucide-react';

import { STYLE_LABEL, TRAVEL_STYLES, type TravelStyle } from '@/api/travel';

export interface StyleInfo {
  value: TravelStyle;
  /** "Cheapest", "Budget-friendly", "Luxury". */
  label: string;
  /** One plain line under the name. */
  line: string;
  icon: LucideIcon;
}

export const STYLE_INFO: Record<TravelStyle, StyleInfo> = {
  cheapest: {
    value: 'cheapest',
    label: STYLE_LABEL.cheapest,
    line: 'The lowest fare and the lowest-priced hotel we can find.',
    icon: PiggyBank,
  },
  balanced: {
    value: 'balanced',
    label: STYLE_LABEL.balanced,
    line: 'A good balance: sensible flight times and a well-rated hotel.',
    icon: Scale,
  },
  luxury: {
    value: 'luxury',
    label: STYLE_LABEL.luxury,
    line: 'The best flight and hotel your budget allows, spending up to it.',
    icon: Gem,
  },
};

/** In the order they are shown: cheapest, the default in the middle, then luxury. */
export const STYLE_OPTIONS: StyleInfo[] = TRAVEL_STYLES.map((style) => STYLE_INFO[style]);
