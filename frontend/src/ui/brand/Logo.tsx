import { useId, type SVGAttributes } from 'react';

import { cn } from '@/lib/cn';

export interface LogoProps extends Omit<SVGAttributes<SVGSVGElement>, 'children'> {
  /** Height and width of the mark in px. Reads cleanly from 16 to 64. */
  size?: number;
  withWordmark?: boolean;
  /** Class for the wrapper when the wordmark is shown. */
  wordmarkClassName?: string;
}

/**
 * The TripPilot mark: a paper plane crossing a horizon arc, on a sunset tile.
 * Drawn in code with theme variables, so the glyph flips ink colour with the theme
 * (dark ink on coral in dark mode, white on terracotta in light mode).
 */
export function LogoMark({ size = 28, className, ...props }: Omit<LogoProps, 'withWordmark'>) {
  const id = useId().replace(/:/g, '');
  const ink = 'rgb(var(--brand-ink))';
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      role="img"
      aria-label="TripPilot"
      className={cn('shrink-0', className)}
      {...props}
    >
      <defs>
        <linearGradient id={`${id}-g`} x1="2" y1="2" x2="30" y2="30" gradientUnits="userSpaceOnUse">
          <stop offset="0" style={{ stopColor: 'rgb(var(--brand))' }} />
          <stop offset="1" style={{ stopColor: 'rgb(var(--brand-2))' }} />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#${id}-g)`} />
      {/* The horizon: a long, shallow arc. */}
      <path
        d="M3.5 24.5C9 18.5 23 18.5 28.5 24.5"
        stroke={ink}
        strokeWidth="1.7"
        strokeLinecap="round"
        opacity="0.5"
      />
      {/* The plane: two folded faces of a paper plane, nose to the upper right. */}
      <path d="M25.5 6.5 7 14l6.2 2.6z" fill={ink} />
      <path d="M25.5 6.5 13.2 16.6l1.4 6.6z" fill={ink} opacity="0.7" />
    </svg>
  );
}

export function Logo({ size = 28, withWordmark = true, wordmarkClassName, className, ...props }: LogoProps) {
  if (!withWordmark) return <LogoMark size={size} className={className} {...props} />;
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <LogoMark size={size} aria-hidden {...props} />
      <span
        className={cn('font-display-soft font-semibold leading-none text-fg', wordmarkClassName)}
        style={{ fontSize: Math.round(size * 0.74) }}
      >
        TripPilot
      </span>
    </span>
  );
}
