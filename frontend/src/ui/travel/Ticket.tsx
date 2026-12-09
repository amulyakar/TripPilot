import type { CSSProperties, HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

import './ticket.css';

export interface TicketProps extends Omit<HTMLAttributes<HTMLDivElement>, 'children'> {
  /** The wide part: route, times, names. */
  main: ReactNode;
  /** The tear-off part: price, gate, barcode. Right on wide tickets, below on narrow ones. */
  stub?: ReactNode;
  tone?: 'default' | 'brand' | 'teal';
  /** A `Stamp` laid over the top-right corner of the main part. Leave it room. */
  stamp?: ReactNode;
  /** Width of the stub when side by side. Default 14.5rem. */
  stubWidth?: string;
  className?: string;
}

/**
 * A boarding-pass surface: notches cut from the shape with a CSS mask (so it works on any
 * background), a perforation at the seam, paper grain, and an optional stamp.
 *
 * The ticket responds to its own width: at 34rem and wider the stub sits to the right,
 * below that it stacks underneath. Give it a width (a block or `w-full`); it uses a container
 * query, so it cannot size itself from its content.
 */
export function Ticket({ main, stub, tone = 'default', stamp, stubWidth, className, style, ...props }: TicketProps) {
  const hasStub = stub !== undefined && stub !== null && stub !== false;
  const vars = stubWidth ? ({ '--stub-w': stubWidth } as CSSProperties) : undefined;
  return (
    <div
      className={cn('tp-ticket', className)}
      data-tone={tone}
      data-has-stub={hasStub}
      style={{ ...vars, ...style }}
      {...props}
    >
      <div className="tp-ticket__body">
        <div className="tp-ticket__main grain">
          {main}
          {stamp ? <div className="tp-ticket__stamp">{stamp}</div> : null}
        </div>
        {hasStub ? <div className="tp-ticket__stub grain">{stub}</div> : null}
      </div>
    </div>
  );
}
