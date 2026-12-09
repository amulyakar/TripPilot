import { useId, type HTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface StampProps extends Omit<HTMLAttributes<HTMLSpanElement>, 'children'> {
  children: ReactNode;
  tone?: 'brand' | 'teal' | 'danger';
  /** Degrees. Default -8. */
  rotate?: number;
}

const TONE: Record<NonNullable<StampProps['tone']>, string> = {
  brand: 'text-brand border-brand',
  teal: 'text-teal border-teal',
  danger: 'text-danger border-danger',
};

/**
 * A rotated passport stamp: a double border, mono capitals, and an ink look made with an
 * SVG displacement and speckle filter (a rough edge and a few worn spots). Purely visual; the
 * text stays real text for screen readers.
 */
export function Stamp({ children, tone = 'brand', rotate = -8, className, style, ...props }: StampProps) {
  const id = useId().replace(/:/g, '');
  return (
    <span
      className={cn(
        'tp-stamp relative inline-flex select-none items-center justify-center whitespace-nowrap rounded-[7px] border-2 p-[3px] opacity-90',
        TONE[tone],
        className,
      )}
      style={{ transform: `rotate(${rotate}deg)`, filter: `url(#${id})`, ...style }}
      {...props}
    >
      <svg aria-hidden width="0" height="0" className="pointer-events-none absolute">
        <filter id={id} x="-8%" y="-12%" width="116%" height="124%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="4" result="rough" />
          <feDisplacementMap in="SourceGraphic" in2="rough" scale="1.7" xChannelSelector="R" yChannelSelector="G" result="edge" />
          <feTurbulence type="fractalNoise" baseFrequency="0.42" numOctaves="3" seed="11" result="wear" />
          <feColorMatrix
            in="wear"
            type="matrix"
            values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -2.6 2.3"
            result="holes"
          />
          <feComposite in="edge" in2="holes" operator="in" />
        </filter>
      </svg>
      <span className="inline-flex items-center rounded-[4px] border border-current px-2.5 py-1 font-mono text-[11px] font-semibold uppercase leading-4 tracking-[0.16em]">
        {children}
      </span>
    </span>
  );
}
