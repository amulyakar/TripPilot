import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { Card } from '@/ui';

export interface ChartTable {
  caption: string;
  head: string[];
  rows: (string | number)[][];
}

/**
 * A titled card around a chart. The drawing is hidden from assistive tech and a
 * visually hidden table carries the same numbers, so a screen reader gets data
 * instead of an unlabelled picture. Colour is never the only signal either:
 * each chart shows its values as text.
 */
export function ChartFrame({
  title,
  description,
  table,
  children,
  className,
  footer,
}: {
  title: string;
  description: string;
  /** Omit for cards that are already real text (lists, chips): they need no table. */
  table?: ChartTable;
  children: ReactNode;
  className?: string;
  footer?: ReactNode;
}) {
  return (
    <Card className={cn('flex flex-col p-5 sm:p-6', className)}>
      <figure className="flex flex-1 flex-col">
        <figcaption className="mb-5">
          <h3 className="font-display text-xl leading-tight text-fg">{title}</h3>
          <p className="mt-1 text-[13px] text-fg-3">{description}</p>
        </figcaption>
        <div aria-hidden={table ? true : undefined} className="flex-1">
          {children}
        </div>
        {table ? (
        <table className="sr-only">
          <caption>{table.caption}</caption>
          <thead>
            <tr>
              {table.head.map((cell) => (
                <th key={cell} scope="col">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, index) => (
              <tr key={index}>
                {row.map((cell, cellIndex) =>
                  cellIndex === 0 ? (
                    <th key={cellIndex} scope="row">
                      {cell}
                    </th>
                  ) : (
                    <td key={cellIndex}>{cell}</td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
        ) : null}
      </figure>
      {footer ? <div className="mt-5 border-t border-line/10 pt-4">{footer}</div> : null}
    </Card>
  );
}
