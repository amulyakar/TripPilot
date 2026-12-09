/**
 * Small line illustrations for the safety cards. Drawn in code, coloured with
 * the theme's tokens (currentColor and CSS variables), so they follow the
 * light and dark themes with no extra assets. All decorative: the card text
 * carries the meaning.
 */

import type { SVGProps } from 'react';

import { cn } from '@/lib/cn';

type Props = SVGProps<SVGSVGElement>;

const base = {
  viewBox: '0 0 160 96',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  'aria-hidden': true,
  focusable: false as const,
};

const ink = 'rgb(var(--fg-3))';
const teal = 'rgb(var(--teal))';
const brand = 'rgb(var(--brand))';
const danger = 'rgb(var(--danger))';

function Padlock({ x, y, n }: { x: number; y: number; n: number }) {
  return (
    <g transform={`translate(${x - 8} ${y - 8})`}>
      <path d="M4 7V5a4 4 0 0 1 8 0v2" stroke={teal} />
      <rect x="1" y="7" width="14" height="10" rx="2.5" fill="rgb(var(--surface))" stroke={teal} />
      <circle cx="8" cy="12" r="1.3" fill={teal} stroke="none" />
      <text x="8" y="-6" textAnchor="middle" fontSize="9" fill={ink} stroke="none">
        {n}
      </text>
    </g>
  );
}

/** Sandbox lock: the same refusal, repeated at four checkpoints on the way to a provider. */
export function SandboxLockArt(props: Props) {
  return (
    <svg {...base} {...props} className={cn('font-mono', props.className)}>
      <line x1="14" y1="52" x2="146" y2="52" stroke={ink} strokeDasharray="1 5" opacity="0.7" />
      {[34, 66, 98, 130].map((x, i) => (
        <Padlock key={x} x={x} y={52} n={i + 1} />
      ))}
      <path d="M8 52h4M148 52h4" stroke={ink} opacity="0.5" />
      <text x="80" y="88" textAnchor="middle" fontSize="8" fill={ink} stroke="none" letterSpacing="1">
        TEST KEYS ONLY
      </text>
    </svg>
  );
}

/** One booking per leg: two identical requests reach the gate, one passes, one is refused. */
export function OneBookingArt(props: Props) {
  return (
    <svg {...base} {...props} className={cn('font-mono', props.className)}>
      {/* the gate */}
      <path d="M66 10v30M66 56v30" stroke={ink} strokeWidth="3" />
      <path d="M62 40h8M62 56h8" stroke={ink} strokeWidth="1.5" opacity="0.6" />
      {/* two requests in */}
      <path d="M12 28h30" stroke={ink} strokeDasharray="1 5" />
      <path d="M12 68h30" stroke={ink} strokeDasharray="1 5" />
      <circle cx="46" cy="28" r="4" fill={brand} stroke="none" />
      <circle cx="46" cy="68" r="4" fill={brand} stroke="none" />
      {/* the first passes through the slot */}
      <path d="M50 28c8 0 10 20 16 20h28" stroke={teal} />
      <path d="M92 43l5 5-5 5" stroke={teal} />
      {/* the second is refused */}
      <path d="M50 68h12" stroke={danger} />
      <path d="M62 62l8 12M70 62l-8 12" stroke={danger} />
      {/* the ticket */}
      <path
        d="M104 34h36a3 3 0 0 1 3 3v6a4 4 0 0 0 0 8v6a3 3 0 0 1-3 3h-36a3 3 0 0 1-3-3v-6a4 4 0 0 0 0-8v-6a3 3 0 0 1 3-3z"
        fill="rgb(var(--surface))"
        stroke={teal}
      />
      <path d="M118 38v18" stroke={teal} strokeDasharray="1.5 3" />
      <path d="M124 43h12M124 49h8" stroke={teal} opacity="0.7" />
    </svg>
  );
}

/** Budget gate: flights, hotel and the held-back reserve stack up under the budget line. */
export function BudgetGateArt(props: Props) {
  return (
    <svg {...base} {...props} className={cn('font-mono', props.className)}>
      <line x1="18" y1="18" x2="142" y2="18" stroke={danger} strokeDasharray="4 4" />
      <text x="142" y="12" textAnchor="end" fontSize="8" fill={danger} stroke="none" letterSpacing="1">
        BUDGET
      </text>
      <g stroke="none">
        <rect x="34" y="62" width="40" height="22" rx="3" fill={brand} opacity="0.9" />
        <rect x="34" y="42" width="40" height="18" rx="3" fill={teal} opacity="0.9" />
        <rect x="34" y="24" width="40" height="16" rx="3" fill="none" stroke={ink} strokeDasharray="3 3" />
      </g>
      <g fontSize="8" fill={ink} stroke="none">
        <text x="84" y="77">flights</text>
        <text x="84" y="55">hotel</text>
        <text x="84" y="35">25% held back</text>
      </g>
      <path d="M124 54l5 5 9-11" stroke={teal} strokeWidth="2" />
    </svg>
  );
}

/** Verified by code: seven checks, all ticked, by arithmetic and records rather than by opinion. */
export function VerifiedArt(props: Props) {
  return (
    <svg {...base} {...props} className={cn('font-mono', props.className)}>
      {[0, 1, 2, 3, 4, 5, 6].map((i) => {
        const cx = 20 + i * 20;
        return (
          <g key={i}>
            <circle cx={cx} cy="38" r="8" fill="rgb(var(--surface))" stroke={teal} />
            <path d={`M${cx - 3.5} 38.5l2.5 2.5 4.5-5.5`} stroke={teal} strokeWidth="1.8" />
          </g>
        );
      })}
      <path d="M12 62h136" stroke={ink} strokeDasharray="1 5" opacity="0.7" />
      <g fontSize="8" fill={ink} stroke="none" letterSpacing="1">
        <text x="12" y="80">7 OF 7 CHECKS, RUN IN CODE</text>
      </g>
    </svg>
  );
}
