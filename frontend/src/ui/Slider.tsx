import * as RSl from '@radix-ui/react-slider';
import { forwardRef, type ComponentPropsWithoutRef, type ElementRef } from 'react';

import { cn } from '@/lib/cn';

export type SliderProps = Omit<ComponentPropsWithoutRef<typeof RSl.Root>, 'value' | 'onValueChange'> & {
  value: number[];
  onValueChange: (value: number[]) => void;
  min: number;
  max: number;
  step?: number;
  /** One label per thumb, in order. A single string labels a single thumb. */
  thumbLabels?: string[];
};

export const Slider = forwardRef<ElementRef<typeof RSl.Root>, SliderProps>(function Slider(
  { className, value, thumbLabels, ...props },
  ref,
) {
  return (
    <RSl.Root
      ref={ref}
      value={value}
      className={cn('relative flex h-11 w-full touch-none select-none items-center', className)}
      {...props}
    >
      <RSl.Track className="relative h-1.5 grow overflow-hidden rounded-full bg-[rgb(var(--line)/var(--control-line))]">
        <RSl.Range className="absolute h-full rounded-full bg-brand-gradient" />
      </RSl.Track>
      {value.map((_, i) => (
        <RSl.Thumb
          key={i}
          aria-label={thumbLabels?.[i] ?? props['aria-label']}
          className={cn(
            'block h-5 w-5 rounded-full border-2 border-brand bg-surface shadow-card outline-none',
            'transition-[box-shadow,transform] duration-150 hover:scale-110',
            'focus-visible:ring-4 focus-visible:ring-brand/25 active:scale-95 disabled:opacity-50',
          )}
        />
      ))}
    </RSl.Root>
  );
});
