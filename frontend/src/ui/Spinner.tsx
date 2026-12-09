import { forwardRef, type SVGAttributes } from 'react';

import { cn } from '@/lib/cn';

const SIZES = { xs: 12, sm: 16, md: 20, lg: 28 } as const;

export interface SpinnerProps extends Omit<SVGAttributes<SVGSVGElement>, 'children'> {
  size?: keyof typeof SIZES | number;
  /** Accessible text. Pass `aria-hidden` instead when a nearby label already says "loading". */
  label?: string;
}

/** A quiet ring spinner. Honours reduced motion through the global rule in index.css. */
export const Spinner = forwardRef<SVGSVGElement, SpinnerProps>(function Spinner(
  { size = 'md', label = 'Loading', className, ...props },
  ref,
) {
  const px = typeof size === 'number' ? size : SIZES[size];
  const decorative = props['aria-hidden'] === true || props['aria-hidden'] === 'true';
  return (
    <svg
      ref={ref}
      width={px}
      height={px}
      viewBox="0 0 24 24"
      fill="none"
      role={decorative ? undefined : 'status'}
      aria-label={decorative ? undefined : label}
      className={cn('shrink-0 animate-spin', className)}
      {...props}
    >
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.22" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
});
