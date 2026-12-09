import * as RT from '@radix-ui/react-tabs';
import { motion, useReducedMotion } from 'motion/react';
import {
  createContext,
  forwardRef,
  useContext,
  useId,
  useState,
  type ComponentPropsWithoutRef,
  type ElementRef,
} from 'react';

import { cn } from '@/lib/cn';

type TabsVariant = 'underline' | 'pill';

interface TabsContextValue {
  value: string | undefined;
  layoutId: string;
  variant: TabsVariant;
}

const TabsContext = createContext<TabsContextValue | null>(null);
const VariantContext = createContext<TabsVariant>('underline');

/**
 * Tabs with an animated active indicator that glides between triggers (a shared
 * `layoutId`). Controlled (`value`) or uncontrolled (`defaultValue`) like Radix.
 */
export const Tabs = forwardRef<ElementRef<typeof RT.Root>, ComponentPropsWithoutRef<typeof RT.Root>>(
  function Tabs({ value: controlled, defaultValue, onValueChange, ...props }, ref) {
    const [inner, setInner] = useState(defaultValue);
    const layoutId = useId();
    const value = controlled ?? inner;
    return (
      <TabsContext.Provider value={{ value, layoutId, variant: 'underline' }}>
        <RT.Root
          ref={ref}
          value={value}
          onValueChange={(next) => {
            setInner(next);
            onValueChange?.(next);
          }}
          {...props}
        />
      </TabsContext.Provider>
    );
  },
);

export interface TabsListProps extends ComponentPropsWithoutRef<typeof RT.List> {
  variant?: TabsVariant;
}

/** Scrolls horizontally when there are many tabs (a trip with 14 days). */
export const TabsList = forwardRef<ElementRef<typeof RT.List>, TabsListProps>(function TabsList(
  { className, variant = 'underline', ...props },
  ref,
) {
  return (
    <VariantContext.Provider value={variant}>
      <RT.List
        ref={ref}
        className={cn(
          'no-scrollbar flex max-w-full items-center overflow-x-auto',
          variant === 'underline'
            ? 'gap-1 border-b border-line/15'
            : 'inline-flex w-fit gap-1 rounded-full border border-line/15 bg-surface-2/70 p-1',
          className,
        )}
        {...props}
      />
    </VariantContext.Provider>
  );
});

export const TabsTrigger = forwardRef<ElementRef<typeof RT.Trigger>, ComponentPropsWithoutRef<typeof RT.Trigger>>(
  function TabsTrigger({ className, children, value, ...props }, ref) {
    const ctx = useContext(TabsContext);
    const variant = useContext(VariantContext);
    const reduce = useReducedMotion();
    const active = ctx?.value === value;
    const transition = reduce ? { duration: 0 } : { type: 'spring' as const, stiffness: 500, damping: 40 };
    return (
      <RT.Trigger
        ref={ref}
        value={value}
        className={cn(
          'relative inline-flex h-11 shrink-0 items-center justify-center whitespace-nowrap px-4 text-sm font-medium',
          'text-fg-3 transition-colors duration-200 hover:text-fg-2 data-[state=active]:text-fg',
          'disabled:pointer-events-none disabled:opacity-40',
          variant === 'pill' && 'h-9 rounded-full',
          className,
        )}
        {...props}
      >
        {active ? (
          variant === 'underline' ? (
            <motion.span
              layoutId={`tab-indicator-${ctx?.layoutId}`}
              className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-brand-gradient"
              transition={transition}
            />
          ) : (
            <motion.span
              layoutId={`tab-indicator-${ctx?.layoutId}`}
              className="absolute inset-0 rounded-full bg-surface-3 shadow-card"
              transition={transition}
            />
          )
        ) : null}
        <span className="relative flex items-center gap-1.5">{children}</span>
      </RT.Trigger>
    );
  },
);

export const TabsContent = forwardRef<ElementRef<typeof RT.Content>, ComponentPropsWithoutRef<typeof RT.Content>>(
  function TabsContent({ className, ...props }, ref) {
    return (
      <RT.Content
        ref={ref}
        className={cn('mt-4 animate-fade-up outline-none focus-visible:ring-2 focus-visible:ring-brand/40', className)}
        {...props}
      />
    );
  },
);
