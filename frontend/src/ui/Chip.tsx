import { Check } from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { renderIcon, type IconProp } from './icon';

export interface ChipProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'onChange' | 'children'> {
  selected?: boolean;
  onSelectedChange?: (selected: boolean) => void;
  icon?: IconProp;
  children: ReactNode;
}

/** A selectable pill (interests, filters). A toggle button: `aria-pressed` carries the state. */
export const Chip = forwardRef<HTMLButtonElement, ChipProps>(function Chip(
  { selected = false, onSelectedChange, icon, children, className, onClick, ...props },
  ref,
) {
  const reduce = useReducedMotion();
  return (
    <button
      ref={ref}
      type="button"
      aria-pressed={selected}
      onClick={(event) => {
        onClick?.(event);
        if (!event.defaultPrevented) onSelectedChange?.(!selected);
      }}
      className={cn(
        'inline-flex h-11 select-none items-center gap-2 rounded-full border px-4 text-sm font-medium',
        'transition-[background-color,border-color,color,transform] duration-200 ease-soft active:scale-[0.97]',
        'disabled:pointer-events-none disabled:opacity-50 md:h-10',
        selected
          ? 'border-brand/50 bg-brand/15 text-brand'
          : 'border-line/20 bg-surface-2/60 text-fg-2 hover:border-line/40 hover:bg-surface-2 hover:text-fg',
        className,
      )}
      {...props}
    >
      <span className="relative flex h-4 w-4 items-center justify-center">
        <AnimatePresence initial={false} mode="popLayout">
          {selected ? (
            <motion.span
              key="check"
              initial={reduce ? false : { scale: 0.4, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={reduce ? undefined : { scale: 0.4, opacity: 0 }}
              transition={{ duration: 0.15 }}
              className="absolute inset-0 flex items-center justify-center"
            >
              <Check className="h-4 w-4" strokeWidth={2.5} aria-hidden />
            </motion.span>
          ) : icon ? (
            <motion.span
              key="icon"
              initial={reduce ? false : { scale: 0.4, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={reduce ? undefined : { scale: 0.4, opacity: 0 }}
              transition={{ duration: 0.15 }}
              className="absolute inset-0 flex items-center justify-center"
            >
              {renderIcon(icon, 'h-4 w-4')}
            </motion.span>
          ) : null}
        </AnimatePresence>
      </span>
      {children}
    </button>
  );
});
