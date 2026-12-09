import { Minus, Plus } from 'lucide-react';
import { useId, type KeyboardEvent } from 'react';

import { cn } from '@/lib/cn';

export interface NumberStepperProps {
  value: number;
  onValueChange: (value: number) => void;
  min: number;
  max: number;
  /** The accessible name ("Travellers"). Visible only with `showLabel`. */
  label: string;
  /** Shown verbatim after the number ("travellers"). */
  unit?: string;
  showLabel?: boolean;
  step?: number;
  className?: string;
  id?: string;
  disabled?: boolean;
}

const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n));

/**
 * `- 2 +`. The number is a focusable spinbutton: ArrowUp/ArrowDown step, Home/End jump
 * to the limits. The two buttons are real buttons for pointer and touch.
 */
export function NumberStepper({
  value,
  onValueChange,
  min,
  max,
  label,
  unit,
  showLabel = false,
  step = 1,
  className,
  id,
  disabled,
}: NumberStepperProps) {
  const generated = useId();
  const labelId = `${id ?? generated}-label`;
  const set = (next: number) => {
    const clamped = clamp(next, min, max);
    if (clamped !== value) onValueChange(clamped);
  };

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (disabled) return;
    if (event.key === 'ArrowUp' || event.key === 'ArrowRight') set(value + step);
    else if (event.key === 'ArrowDown' || event.key === 'ArrowLeft') set(value - step);
    else if (event.key === 'Home') set(min);
    else if (event.key === 'End') set(max);
    else return;
    event.preventDefault();
  }

  const button = cn(
    'flex h-11 w-11 items-center justify-center rounded-full border border-line/20 bg-surface-2 text-fg-2',
    'transition-[background-color,border-color,color,transform] duration-150 ease-soft',
    'hover:border-line/40 hover:bg-surface-3 hover:text-fg active:scale-90',
    'disabled:pointer-events-none disabled:opacity-35 md:h-9 md:w-9',
  );

  return (
    <div className={cn('flex items-center justify-between gap-4', className)}>
      <span id={labelId} className={showLabel ? 'text-sm font-medium text-fg-2' : 'sr-only'}>
        {label}
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          className={button}
          aria-label={`Decrease ${label.toLowerCase()}`}
          disabled={disabled || value <= min}
          onClick={() => set(value - step)}
        >
          <Minus className="h-4 w-4" aria-hidden />
        </button>
        <div
          id={id}
          role="spinbutton"
          tabIndex={disabled ? -1 : 0}
          aria-labelledby={labelId}
          aria-valuenow={value}
          aria-valuemin={min}
          aria-valuemax={max}
          aria-valuetext={unit ? `${value} ${unit}` : String(value)}
          aria-disabled={disabled || undefined}
          onKeyDown={onKeyDown}
          className="flex min-w-[4.25rem] items-baseline justify-center gap-1.5 rounded-md px-2 py-1 text-center"
        >
          <span className="tabular font-display text-2xl font-medium leading-none text-fg">{value}</span>
          {unit ? <span className="text-[13px] text-fg-3">{unit}</span> : null}
        </div>
        <button
          type="button"
          className={button}
          aria-label={`Increase ${label.toLowerCase()}`}
          disabled={disabled || value >= max}
          onClick={() => set(value + step)}
        >
          <Plus className="h-4 w-4" aria-hidden />
        </button>
      </div>
    </div>
  );
}
