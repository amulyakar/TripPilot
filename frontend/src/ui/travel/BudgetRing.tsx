import { motion, useReducedMotion } from 'motion/react';
import { useMemo } from 'react';

import { cn } from '@/lib/cn';
import { formatMoney } from '@/lib/format';

export type BudgetTone = 'brand' | 'sky' | 'teal' | 'violet' | 'warning' | 'danger' | 'muted';

export interface BudgetSegment {
  label: string;
  value: number;
  tone: BudgetTone;
}

export interface BudgetRingProps {
  segments: BudgetSegment[];
  total: number;
  currency: string;
  /** Diameter in px. Default 200. */
  size?: number;
  className?: string;
}

const STROKE: Record<BudgetTone, string> = {
  brand: 'rgb(var(--brand))',
  sky: 'rgb(var(--sky))',
  teal: 'rgb(var(--teal))',
  violet: 'rgb(var(--violet))',
  warning: 'rgb(var(--warning))',
  danger: 'rgb(var(--danger))',
  muted: 'rgb(var(--fg-3))',
};

const R = 48;
const C = 2 * Math.PI * R;
const GAP = 2.2;

/**
 * A segmented donut. Each segment is a share of `total`; what is left is the track. The centre
 * shows what remains. Over budget, every segment turns danger and the centre says by how much.
 */
export function BudgetRing({ segments, total, currency, size = 200, className }: BudgetRingProps) {
  const reduce = useReducedMotion();

  const model = useMemo(() => {
    const spent = segments.reduce((sum, s) => sum + Math.max(0, s.value), 0);
    const remaining = total - spent;
    const over = remaining < 0;
    // Over budget: the ring is full and shares are of what was spent.
    const denominator = over || total <= 0 ? Math.max(spent, 1) : total;
    let start = 0;
    const arcs = segments
      .filter((s) => s.value > 0)
      .map((s, i) => {
        const share = Math.min(1, s.value / denominator);
        const length = Math.max(0, share * C - GAP);
        const arc = { ...s, length, start, tone: over ? ('danger' as const) : s.tone, fade: over ? 1 - i * 0.28 : 1 };
        start += share * C;
        return arc;
      });
    return { spent, remaining, over, arcs };
  }, [segments, total]);

  const centre = model.over ? Math.abs(model.remaining) : Math.max(0, model.remaining);
  const label = `Budget ${formatMoney(total, currency)}: ${segments
    .map((s) => `${s.label} ${formatMoney(s.value, currency)}`)
    .join(', ')}. ${
    model.over ? `Over budget by ${formatMoney(centre, currency)}` : `${formatMoney(centre, currency)} left`
  }.`;

  return (
    <div className={cn('relative inline-block', className)} style={{ width: size, height: size }}>
      <svg viewBox="0 0 120 120" width={size} height={size} role="img" aria-label={label}>
        <circle cx="60" cy="60" r={R} fill="none" stroke="rgb(var(--surface-3))" strokeWidth="12" />
        <g transform="rotate(-90 60 60)">
          {model.arcs.map((arc, i) => (
            <motion.circle
              key={`${arc.label}-${i}`}
              cx="60"
              cy="60"
              r={R}
              fill="none"
              stroke={STROKE[arc.tone]}
              strokeOpacity={arc.fade}
              strokeWidth="12"
              strokeDashoffset={-arc.start - GAP / 2}
              initial={reduce ? false : { strokeDasharray: `0 ${C}` }}
              animate={{ strokeDasharray: `${arc.length} ${C - arc.length}` }}
              transition={{ duration: 0.9, delay: 0.1 + i * 0.12, ease: [0.22, 1, 0.36, 1] }}
            />
          ))}
        </g>
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center" aria-hidden>
        <span
          className={cn('tabular font-display font-medium leading-none', model.over ? 'text-danger' : 'text-fg')}
          style={{ fontSize: Math.round(size * 0.15) }}
        >
          {model.over ? '+' : ''}
          {formatMoney(centre, currency, { compact: centre >= 1_000_000 })}
        </span>
        <span className="mt-1.5 font-mono text-2xs uppercase tracking-wider text-fg-3">
          {model.over ? 'over budget' : 'left'}
        </span>
      </div>
    </div>
  );
}
