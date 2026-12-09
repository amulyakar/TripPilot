import { Check } from 'lucide-react';
import { useId } from 'react';

import type { TravelStyle } from '@/api/travel';
import { cn } from '@/lib/cn';

import { STYLE_OPTIONS, type StyleInfo } from '@/lib/travelStyles';

interface TravelStyleFieldProps {
  value: TravelStyle;
  onValueChange: (style: TravelStyle) => void;
  disabled?: boolean;
  className?: string;
}

function StyleCard({
  option,
  name,
  checked,
  disabled,
  onSelect,
}: {
  option: StyleInfo;
  name: string;
  checked: boolean;
  disabled?: boolean;
  onSelect: () => void;
}) {
  const id = useId();
  const Icon = option.icon;
  return (
    <label className={cn('relative block', disabled ? 'cursor-not-allowed' : 'cursor-pointer')} data-style={option.value}>
      {/* A real radio, hidden but focusable: arrow keys, Space and screen readers work as the browser defines. */}
      <input
        type="radio"
        name={name}
        value={option.value}
        checked={checked}
        disabled={disabled}
        onChange={onSelect}
        aria-labelledby={`${id}-name`}
        aria-describedby={`${id}-line`}
        className="peer sr-only"
      />
      <span
        className={cn(
          'flex h-full min-h-[4.5rem] items-start gap-3.5 rounded-lg border p-3.5 sm:min-h-[8.5rem] sm:flex-col sm:gap-3 sm:p-4',
          'border-[rgb(var(--line)/var(--control-line))] bg-surface-2/50 transition-[background-color,border-color,box-shadow] duration-200 ease-soft',
          'hover:border-line/50 hover:bg-surface-2',
          'peer-checked:border-brand peer-checked:bg-brand/10 peer-checked:shadow-card',
          'peer-focus-visible:ring-2 peer-focus-visible:ring-brand peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-bg',
          'peer-disabled:opacity-60',
        )}
      >
        <span
          aria-hidden
          className={cn(
            'grid h-10 w-10 shrink-0 place-items-center rounded-md ring-1 transition-colors duration-200',
            checked ? 'bg-brand/20 text-brand ring-brand/40' : 'bg-surface-3/60 text-fg-2 ring-line/10',
          )}
        >
          <Icon className="h-5 w-5" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center justify-between gap-2">
            <span id={`${id}-name`} className="font-display text-lg font-medium leading-tight text-fg">
              {option.label}
            </span>
            {/* Colour is not the only signal: the chosen card also carries a tick. */}
            <span
              aria-hidden
              className={cn(
                'grid h-5 w-5 shrink-0 place-items-center rounded-full border transition-colors duration-200',
                checked ? 'border-brand bg-brand text-brand-ink' : 'border-line/40 text-transparent',
              )}
            >
              <Check className="h-3 w-3" strokeWidth={3} />
            </span>
          </span>
          <span id={`${id}-line`} className="mt-1 block text-[13px] leading-5 text-fg-2">
            {option.line}
          </span>
        </span>
      </span>
    </label>
  );
}

/**
 * "Travel style": three cards in one radio group. Cheapest, Budget-friendly (the
 * default) and Luxury say how the plan should pick its flight and its hotel.
 */
export function TravelStyleField({ value, onValueChange, disabled, className }: TravelStyleFieldProps) {
  const groupId = useId();
  const labelId = `${groupId}-label`;
  return (
    <div className={cn('space-y-2.5', className)} data-plan-field="style">
      <div className="flex items-baseline justify-between gap-3">
        <p id={labelId} className="text-[13px] font-medium leading-5 text-fg-2">
          Travel style
        </p>
        <p className="hidden font-mono text-2xs uppercase tracking-[0.14em] text-fg-3 sm:block">Within your budget</p>
      </div>
      <div
        role="radiogroup"
        aria-labelledby={labelId}
        className="grid grid-cols-1 gap-2.5 sm:grid-cols-3 sm:gap-3"
      >
        {STYLE_OPTIONS.map((option) => (
          <StyleCard
            key={option.value}
            option={option}
            name={`${groupId}-style`}
            checked={value === option.value}
            disabled={disabled}
            onSelect={() => onValueChange(option.value)}
          />
        ))}
      </div>
    </div>
  );
}
