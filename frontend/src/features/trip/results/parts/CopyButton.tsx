import { Check, Copy } from 'lucide-react';

import { cn } from '@/lib/cn';

import { useCopy } from './useCopy';

interface CopyButtonProps {
  value: string;
  /** What is being copied, for the accessible name: "booking reference". */
  label: string;
  className?: string;
}

/**
 * A small icon button that copies `value`. The hit area is extended to 44 px
 * with a pseudo-element so the visual stays quiet next to a mono reference.
 */
export function CopyButton({ value, label, className }: CopyButtonProps) {
  const { copied, copy } = useCopy();
  return (
    <>
      <button
        type="button"
        onClick={() => void copy(value)}
        aria-label={copied ? `Copied ${label}` : `Copy ${label}`}
        className={cn(
          'relative inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line/15 bg-surface-2/70 text-fg-3',
          'transition-colors duration-200 hover:border-line/30 hover:bg-surface-3 hover:text-fg',
          "before:absolute before:-inset-1.5 before:content-['']",
          copied && 'border-teal/40 bg-teal/10 text-teal',
          className,
        )}
      >
        {copied ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {copied ? `Copied ${label}` : ''}
      </span>
    </>
  );
}
