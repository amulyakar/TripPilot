import { AlertCircle } from 'lucide-react';
import {
  Children,
  cloneElement,
  isValidElement,
  useId,
  type HTMLAttributes,
  type LabelHTMLAttributes,
  type ReactElement,
  type ReactNode,
} from 'react';

import { cn } from '@/lib/cn';

export interface FieldProps {
  label: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  /** The control's id. Generated when omitted and injected into the single child. */
  htmlFor?: string;
  required?: boolean;
  className?: string;
  /** Hide the visible label but keep it for screen readers. */
  hideLabel?: boolean;
  children: ReactNode;
}

type ControlProps = {
  id?: string;
  'aria-describedby'?: string;
  'aria-invalid'?: boolean;
};

/**
 * Label, control and message. It generates ids and wires `htmlFor`, `aria-describedby`
 * and `aria-invalid` into the single child control, so `<Field label="Email"><Input /></Field>`
 * is fully labelled with no further work. The error is announced politely.
 */
export function Field({
  label,
  hint,
  error,
  htmlFor,
  required,
  className,
  hideLabel,
  children,
}: FieldProps) {
  const generated = useId();
  const only = Children.count(children) === 1 ? Children.toArray(children)[0] : null;
  const childId = isValidElement(only) ? (only.props as ControlProps).id : undefined;
  const id = htmlFor ?? childId ?? generated;
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [error ? errorId : null, hint ? hintId : null].filter(Boolean).join(' ') || undefined;

  const control = isValidElement(only)
    ? cloneElement(only as ReactElement<ControlProps>, {
        id,
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : (only.props as ControlProps)['aria-invalid'],
      })
    : children;

  return (
    <div className={cn('flex min-w-0 flex-col', className)}>
      <Label id={`${id}-label`} htmlFor={id} className={hideLabel ? 'sr-only' : 'mb-1.5'}>
        {label}
        {required ? (
          <span aria-hidden className="ml-0.5 text-brand">
            *
          </span>
        ) : null}
      </Label>
      {control}
      <div aria-live="polite">
        {error ? (
          <p id={errorId} className="mt-1.5 flex items-start gap-1.5 text-[13px] leading-5 text-danger">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>{error}</span>
          </p>
        ) : null}
      </div>
      {hint ? (
        <p id={hintId} className="mt-1.5 text-[13px] leading-5 text-fg-3">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export function Label({ className, ...props }: LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn('text-[13px] font-medium leading-5 text-fg-2', className)} {...props} />;
}

export function FieldGroup({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('grid gap-4', className)} {...props} />;
}
