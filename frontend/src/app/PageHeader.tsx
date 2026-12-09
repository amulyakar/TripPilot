import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface PageHeaderProps {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  /** A small mono label above the title ("MY TRIPS"). */
  eyebrow?: ReactNode;
  className?: string;
}

/** The page title block: eyebrow, serif title, one line of sub-copy, actions on the right. */
export function PageHeader({ title, subtitle, actions, eyebrow, className }: PageHeaderProps) {
  return (
    <header className={cn('flex flex-col gap-4 pb-6 md:flex-row md:items-end md:justify-between md:pb-8', className)}>
      <div className="min-w-0 max-w-3xl animate-fade-up">
        {eyebrow ? (
          <p className="mb-2 font-mono text-2xs font-medium uppercase tracking-[0.18em] text-brand">{eyebrow}</p>
        ) : null}
        <h1 className="font-display text-[32px] font-medium leading-[1.1] tracking-tight text-fg md:text-[44px]">
          {title}
        </h1>
        {subtitle ? <p className="mt-3 text-base leading-7 text-fg-2">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

const WIDTHS = {
  narrow: 'max-w-[800px]',
  default: 'max-w-[1280px]',
  wide: 'max-w-[1536px]',
} as const;

export interface PageContainerProps {
  children: ReactNode;
  width?: keyof typeof WIDTHS;
  className?: string;
}

/** Page gutters (16 on phones, 32 from tablet) and the 1280 content width. */
export function PageContainer({ children, width = 'default', className }: PageContainerProps) {
  return (
    <div className={cn('mx-auto w-full px-4 py-6 md:px-8 md:py-10', WIDTHS[width], className)}>{children}</div>
  );
}
