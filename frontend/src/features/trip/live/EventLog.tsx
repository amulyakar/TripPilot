/**
 * The event log: every event of the run in plain words, newest first, in mono
 * with timestamps. Collapsed by default so it adds no noise, but its header
 * always shows the latest line, which keeps a quiet page feeling alive.
 */

import { ChevronDown, Terminal } from 'lucide-react';
import { useId, useMemo, useState } from 'react';

import type { StreamEvent } from '@/api/types';
import { cn } from '@/lib/cn';
import { Card } from '@/ui';

import { buildLog, type LogTone } from './events';
import type { RunModel } from './model';
import { formatLogTime } from './time';

const DOT: Record<LogTone, string> = {
  neutral: 'bg-fg-3',
  info: 'bg-sky',
  success: 'bg-teal',
  warning: 'bg-warning',
  danger: 'bg-danger',
};

interface Props {
  events: StreamEvent[];
  run: RunModel | null;
  defaultOpen?: boolean;
}

export function EventLog({ events, run, defaultOpen = false }: Props) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();
  const lines = useMemo(() => buildLog(events, run), [events, run]);
  const latest = lines[0];

  return (
    <Card className="overflow-hidden">
      <h2 className="m-0">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          aria-controls={panelId}
          className="flex w-full items-center gap-3 px-4 py-3.5 text-left transition-colors hover:bg-surface-2/50 sm:px-5"
        >
          <Terminal className="h-4 w-4 shrink-0 text-fg-3" aria-hidden />
          <span className="shrink-0 font-display text-base font-medium text-fg">Event log</span>
          <span className="shrink-0 rounded-full bg-surface-3/70 px-2 py-0.5 font-mono text-[11px] text-fg-3" data-testid="event-count">
            {lines.length}
          </span>
          {!open && latest ? (
            <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-fg-3" aria-hidden>
              {latest.text}
            </span>
          ) : (
            <span className="flex-1" />
          )}
          <ChevronDown className={cn('h-4 w-4 shrink-0 text-fg-3 transition-transform duration-200', open && 'rotate-180')} aria-hidden />
        </button>
      </h2>
      {open ? (
        <div id={panelId} className="border-t border-line/10">
          {lines.length === 0 ? (
            <p className="px-5 py-6 text-sm text-fg-3">Nothing has happened yet. Events appear here as they arrive.</p>
          ) : (
            <ol className="max-h-80 overflow-y-auto px-4 py-2 font-mono text-[12px] leading-5 sm:px-5" aria-label="Events, newest first">
              {lines.map((line) => (
                <li key={line.id} className="flex items-baseline gap-3 py-1.5" data-tone={line.tone}>
                  <time className="tabular w-[4.75rem] shrink-0 text-fg-3">{line.at !== null ? formatLogTime(line.at) : '--:--:--'}</time>
                  <span aria-hidden className={cn('relative top-[-1px] h-1.5 w-1.5 shrink-0 self-center rounded-full', DOT[line.tone])} />
                  <span className="min-w-0 flex-1 break-words text-fg-2">{line.text}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      ) : null}
    </Card>
  );
}
