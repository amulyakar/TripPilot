import * as RSw from '@radix-ui/react-switch';
import { forwardRef, type ComponentPropsWithoutRef, type ElementRef } from 'react';

import { cn } from '@/lib/cn';

export type SwitchProps = ComponentPropsWithoutRef<typeof RSw.Root>;

export const Switch = forwardRef<ElementRef<typeof RSw.Root>, SwitchProps>(function Switch(
  { className, ...props },
  ref,
) {
  return (
    <RSw.Root
      ref={ref}
      className={cn(
        'peer relative inline-flex h-7 w-12 shrink-0 cursor-pointer items-center rounded-full border border-[rgb(var(--line)/var(--control-line))] bg-surface-3',
        'transition-colors duration-200 ease-soft data-[state=checked]:border-transparent data-[state=checked]:bg-brand',
        'disabled:cursor-not-allowed disabled:opacity-50',
        // 44px touch target without a bigger visual.
        "before:absolute before:-inset-y-2 before:inset-x-0 before:content-['']",
        className,
      )}
      {...props}
    >
      <RSw.Thumb
        className={cn(
          'pointer-events-none block h-5 w-5 translate-x-1 rounded-full bg-fg-2 shadow-card',
          'transition-transform duration-200 ease-soft data-[state=checked]:translate-x-6 data-[state=checked]:bg-brand-ink',
        )}
      />
    </RSw.Root>
  );
});
