import { Check, CircleAlert } from 'lucide-react';
import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { Badge } from '@/ui';

import { budgetMarker, deltaOf } from './model';

/** "Fits your budget" or "Over budget by ₹1,200": an icon and words, never colour alone. */
export function BudgetBadge({
  option,
  currency,
}: {
  option: { within_budget: boolean; remaining: number };
  currency: string;
}) {
  const marker = budgetMarker(option, currency);
  return (
    <Badge
      tone={marker.fits ? 'success' : 'danger'}
      icon={marker.fits ? Check : CircleAlert}
      data-testid={marker.fits ? 'fits-budget' : 'over-budget'}
    >
      {marker.label}
      {marker.detail ? ` ${marker.detail}` : ''}
    </Badge>
  );
}

const DELTA_TONE = {
  current: 'text-brand',
  same: 'text-fg-2',
  cheaper: 'text-success',
  dearer: 'text-fg-2',
  unknown: 'text-fg-3',
} as const;

/** The price against the current choice: "₹600 less", "₹1,200 more", "Your current choice". */
export function DeltaText({
  selected,
  difference,
  currency,
  className,
}: {
  selected: boolean;
  difference: number | null | undefined;
  currency: string;
  className?: string;
}) {
  const delta = deltaOf(selected, difference, currency);
  if (!delta.text) return null;
  return (
    <p
      data-testid="price-difference"
      className={cn('tabular text-[13px] font-medium', DELTA_TONE[delta.kind], className)}
    >
      {delta.text}
    </p>
  );
}

/** One line of calm red under a dialog's list: what went wrong and that nothing changed. */
export function InlineError({ children }: { children: ReactNode }) {
  return (
    <div
      role="alert"
      data-testid="review-error"
      className="mt-4 flex items-start gap-3 rounded-md border border-danger/30 bg-danger/10 p-3.5"
    >
      <CircleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
      <p className="min-w-0 text-sm leading-relaxed text-fg-2">{children}</p>
    </div>
  );
}
