import { ExternalLink as ExternalIcon } from 'lucide-react';
import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { safeHref } from '../model/sources';

interface ExternalLinkProps {
  href: string | null | undefined;
  children: ReactNode;
  className?: string;
  /** Hide the trailing arrow icon. */
  bare?: boolean;
}

/**
 * An outbound link that opens in a new tab. A URL that is not plain http(s)
 * renders as text, never as a link, so a hostile `javascript:` source cannot run.
 */
export function ExternalLink({ href, children, className, bare }: ExternalLinkProps) {
  const safe = safeHref(href);
  if (!safe) return <span className={className}>{children}</span>;
  return (
    <a
      href={safe}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        'inline-flex items-center gap-1 rounded-sm underline-offset-4 transition-colors hover:underline',
        className,
      )}
    >
      {children}
      {bare ? null : <ExternalIcon className="h-3.5 w-3.5 shrink-0 opacity-70" aria-hidden />}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}
