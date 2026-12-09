import { ChevronDown } from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { useId, useState, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

interface DisclosureProps {
  label: ReactNode;
  /** A count shown after the label, "Other flights (8)". */
  count?: number;
  defaultOpen?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode;
  className?: string;
  buttonClassName?: string;
}

/** A button that shows and hides a region, with a height animation that respects reduced motion. */
export function Disclosure({
  label,
  count,
  defaultOpen = false,
  open: controlled,
  onOpenChange,
  children,
  className,
  buttonClassName,
}: DisclosureProps) {
  const [inner, setInner] = useState(defaultOpen);
  const open = controlled ?? inner;
  const reduce = useReducedMotion();
  const regionId = useId();

  const toggle = () => {
    const next = !open;
    setInner(next);
    onOpenChange?.(next);
  };

  return (
    <div className={className}>
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={regionId}
        className={cn(
          'group flex min-h-11 w-full items-center justify-between gap-3 rounded-md px-1 text-left text-sm font-medium text-fg-2',
          'transition-colors hover:text-fg',
          buttonClassName,
        )}
      >
        <span>
          {label}
          {count !== undefined ? <span className="ml-1.5 font-mono text-xs text-fg-3">({count})</span> : null}
        </span>
        <ChevronDown
          className={cn('h-4 w-4 shrink-0 text-fg-3 transition-transform duration-200', open && 'rotate-180')}
          aria-hidden
        />
      </button>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            key="body"
            id={regionId}
            initial={reduce ? false : { height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={reduce ? { opacity: 0, transition: { duration: 0 } } : { height: 0, opacity: 0 }}
            transition={{ duration: reduce ? 0 : 0.28, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            {children}
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
