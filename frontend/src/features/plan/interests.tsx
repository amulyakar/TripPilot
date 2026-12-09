import {
  Baby,
  Castle,
  Frame,
  Landmark,
  Martini,
  Mountain,
  ShoppingBag,
  TreePine,
  UtensilsCrossed,
  Waves,
  type LucideIcon,
} from 'lucide-react';

import type { INTEREST_LABELS } from './tripForm';

type InterestLabel = (typeof INTEREST_LABELS)[number];

/** One icon per interest chip. */
export const INTEREST_ICONS: Record<InterestLabel, LucideIcon> = {
  Beaches: Waves,
  Food: UtensilsCrossed,
  History: Castle,
  Museums: Frame,
  Nature: TreePine,
  Adventure: Mountain,
  Shopping: ShoppingBag,
  Nightlife: Martini,
  Temples: Landmark,
  Family: Baby,
};
