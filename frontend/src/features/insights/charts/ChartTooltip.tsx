import type { ReactNode } from 'react';

export interface TooltipRow {
  label: string;
  value: ReactNode;
  color?: string;
}

/** The hover card shared by every chart: themed with classes, since it is HTML, not SVG. */
export function TooltipCard({ title, rows }: { title?: string; rows: TooltipRow[] }) {
  return (
    <div className="min-w-32 rounded-md border border-line/20 bg-surface-2 px-3 py-2 text-[13px] shadow-pop">
      {title ? <p className="mb-1 font-mono text-2xs uppercase tracking-wider text-fg-3">{title}</p> : null}
      <ul className="space-y-1">
        {rows.map((row) => (
          <li key={row.label} className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-2 text-fg-2">
              {row.color ? <span aria-hidden className="size-2 rounded-full" style={{ background: row.color }} /> : null}
              {row.label}
            </span>
            <span className="tabular font-medium text-fg">{row.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
