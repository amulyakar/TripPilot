import * as RS from '@radix-ui/react-select';
import { Check, ChevronDown } from 'lucide-react';
import { forwardRef, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { renderIcon, type IconProp } from './icon';
import { controlSurface } from './Input';

export interface SelectOption {
  value: string;
  label: ReactNode;
  icon?: IconProp;
}

export interface SelectProps {
  value: string;
  onValueChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  'aria-label'?: string;
  id?: string;
  name?: string;
  disabled?: boolean;
  invalid?: boolean;
  className?: string;
  contentClassName?: string;
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
}

/** A themed Radix select. Items can carry an icon. Works inside a `Field` (id and aria are forwarded). */
export const Select = forwardRef<HTMLButtonElement, SelectProps>(function Select(
  {
    value,
    onValueChange,
    options,
    placeholder = 'Select',
    className,
    contentClassName,
    invalid,
    disabled,
    id,
    name,
    ...aria
  },
  ref,
) {
  const isInvalid = invalid || aria['aria-invalid'];
  return (
    <RS.Root value={value} onValueChange={onValueChange} disabled={disabled} name={name}>
      <RS.Trigger
        ref={ref}
        id={id}
        aria-label={aria['aria-label']}
        aria-describedby={aria['aria-describedby']}
        aria-invalid={isInvalid || undefined}
        className={cn(
          controlSurface,
          'group flex h-11 w-full items-center justify-between gap-2 px-3.5 text-left text-base outline-none md:text-sm',
          'data-[placeholder]:text-fg-3 data-[state=open]:border-brand data-[state=open]:ring-4 data-[state=open]:ring-brand/15',
          'disabled:pointer-events-none disabled:opacity-55',
          className,
        )}
      >
        <span className="flex min-w-0 items-center gap-2 truncate">
          <RS.Value placeholder={placeholder} />
        </span>
        <RS.Icon>
          <ChevronDown
            className="h-4 w-4 text-fg-3 transition-transform duration-200 group-data-[state=open]:rotate-180"
            aria-hidden
          />
        </RS.Icon>
      </RS.Trigger>
      <RS.Portal>
        <RS.Content
          position="popper"
          sideOffset={6}
          collisionPadding={12}
          className={cn(
            'tp-pop z-[70] max-h-[min(20rem,var(--radix-select-content-available-height))] min-w-[var(--radix-select-trigger-width)] overflow-hidden',
            'rounded-lg border border-line/20 bg-surface-2 text-fg shadow-pop',
            contentClassName,
          )}
        >
          <RS.Viewport className="p-1.5">
            {options.map((option) => (
              <RS.Item
                key={option.value}
                value={option.value}
                className={cn(
                  'relative flex min-h-10 cursor-pointer select-none items-center gap-2 rounded-md py-2 pl-3 pr-9 text-sm outline-none',
                  'text-fg-2 data-[highlighted]:bg-surface-3 data-[highlighted]:text-fg data-[state=checked]:text-fg',
                  'data-[disabled]:pointer-events-none data-[disabled]:opacity-40',
                )}
              >
                <RS.ItemText>
                  <span className="flex items-center gap-2">
                    {option.icon ? renderIcon(option.icon, 'h-4 w-4 text-fg-3') : null}
                    {option.label}
                  </span>
                </RS.ItemText>
                <RS.ItemIndicator className="absolute right-3 flex items-center text-brand">
                  <Check className="h-4 w-4" aria-hidden />
                </RS.ItemIndicator>
              </RS.Item>
            ))}
          </RS.Viewport>
        </RS.Content>
      </RS.Portal>
    </RS.Root>
  );
});
