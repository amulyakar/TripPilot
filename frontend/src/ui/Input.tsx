import { forwardRef, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

import { renderIcon, type IconProp } from './icon';

export const controlSurface = [
  'rounded-md border border-[rgb(var(--line)/var(--control-line))] bg-surface-2/70 text-fg shadow-inset',
  'transition-[border-color,box-shadow,background-color] duration-200',
  'hover:border-line/90 focus-within:border-brand focus-within:ring-4 focus-within:ring-brand/15',
  'aria-[invalid=true]:border-danger/70 aria-[invalid=true]:focus-within:ring-danger/15',
  'data-[invalid=true]:border-danger/70 data-[invalid=true]:focus-within:ring-danger/15',
].join(' ');

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'size'> {
  leftIcon?: IconProp;
  rightSlot?: ReactNode;
  invalid?: boolean;
  /** Classes for the visible wrapper (width, height). `className` goes to the same place. */
  wrapperClassName?: string;
}

/**
 * A text input. The visible box is a wrapper so icons and a right-hand slot (a "show
 * password" button, a unit) sit inside it; `ref` points at the real `<input>`.
 */
export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { leftIcon, rightSlot, invalid, className, wrapperClassName, disabled, ...props },
  ref,
) {
  const isInvalid = invalid || props['aria-invalid'] === true || props['aria-invalid'] === 'true';
  return (
    <div
      data-invalid={isInvalid || undefined}
      className={cn(
        controlSurface,
        'flex h-11 items-center gap-2 px-3.5',
        disabled && 'pointer-events-none opacity-55',
        wrapperClassName,
        className,
      )}
    >
      {leftIcon ? (
        <span className="flex shrink-0 text-fg-3">{renderIcon(leftIcon, 'h-4 w-4')}</span>
      ) : null}
      <input
        ref={ref}
        disabled={disabled}
        aria-invalid={isInvalid || undefined}
        className={cn(
          'h-full min-w-0 flex-1 border-0 bg-transparent p-0 text-base text-fg outline-none md:text-sm',
          'placeholder:text-fg-3 focus-visible:outline-none',
        )}
        {...props}
      />
      {rightSlot ? <span className="flex shrink-0 items-center text-fg-3">{rightSlot}</span> : null}
    </div>
  );
});

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea(
  { invalid, className, ...props },
  ref,
) {
  const isInvalid = invalid || props['aria-invalid'] === true || props['aria-invalid'] === 'true';
  return (
    <textarea
      ref={ref}
      aria-invalid={isInvalid || undefined}
      className={cn(
        controlSurface,
        'min-h-28 w-full resize-y px-3.5 py-3 text-base leading-6 outline-none md:text-sm',
        'placeholder:text-fg-3 focus:border-brand focus:ring-4 focus:ring-brand/15 focus-visible:outline-none',
        'aria-[invalid=true]:focus:ring-danger/15 disabled:pointer-events-none disabled:opacity-55',
        className,
      )}
      {...props}
    />
  );
});
