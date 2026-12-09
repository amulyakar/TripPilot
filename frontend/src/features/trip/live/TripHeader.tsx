/**
 * The page header while a run is live (and for runs that did not finish):
 * route, dates, travellers and budget as a calm summary, the status, and the
 * Stop button.
 */

import { CalendarDays, Square, Users, Wallet } from 'lucide-react';
import { useState } from 'react';

import { daysBetween, toTravelStyle, type TripFields } from '@/api/travel';
import type { Workflow, WorkflowStatus } from '@/api/types';
import { formatDateRange, formatMoney, pluralize } from '@/lib/format';
import { STYLE_INFO } from '@/lib/travelStyles';
import {
  Badge,
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/ui';

type Tone = 'neutral' | 'brand' | 'success' | 'warning' | 'danger' | 'info' | 'violet';

export function statusLook(
  status: WorkflowStatus | 'streaming',
  opts: { awaitingApproval?: boolean; cancelling?: boolean } = {},
): { label: string; tone: Tone; dot: boolean } {
  if (opts.cancelling) return { label: 'Stopping', tone: 'warning', dot: true };
  if (opts.awaitingApproval) return { label: 'Needs your OK', tone: 'warning', dot: true };
  switch (status) {
    case 'pending':
      return { label: 'Queued', tone: 'neutral', dot: true };
    case 'streaming':
    case 'running':
    case 'awaiting_approval':
      return { label: 'Planning', tone: 'brand', dot: true };
    case 'completed':
      return { label: 'Planned', tone: 'success', dot: false };
    case 'completed_with_warnings':
      return { label: 'Planned, with notes', tone: 'warning', dot: false };
    case 'completed_with_errors':
      return { label: 'Partly planned', tone: 'warning', dot: false };
    case 'failed':
      return { label: 'Failed', tone: 'danger', dot: false };
    case 'cancelled':
      return { label: 'Stopped', tone: 'neutral', dot: false };
    case 'interrupted':
      return { label: 'Interrupted', tone: 'warning', dot: false };
    default:
      return { label: String(status), tone: 'neutral', dot: false };
  }
}

export function StatusBadge({
  status,
  awaitingApproval,
  cancelling,
}: {
  status: WorkflowStatus | 'streaming';
  awaitingApproval?: boolean;
  cancelling?: boolean;
}) {
  const look = statusLook(status, { awaitingApproval, cancelling });
  return (
    <Badge tone={look.tone} variant="soft" dot={look.dot} data-testid="status-badge">
      {look.label}
    </Badge>
  );
}

function Meta({ icon: Icon, children }: { icon: typeof Users; children: React.ReactNode }) {
  return (
    <li className="inline-flex items-center gap-2 text-sm text-fg-2">
      <Icon className="h-4 w-4 text-fg-3" aria-hidden />
      <span className="tabular">{children}</span>
    </li>
  );
}

interface StopProps {
  onCancel: () => void;
  cancelling: boolean;
}

/** Stop, with a confirm: ending a run is not something to do by accident. */
export function StopControl({ onCancel, cancelling }: StopProps) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        variant="outline"
        size="sm"
        leftIcon={Square}
        onClick={() => setOpen(true)}
        disabled={cancelling}
        loading={cancelling}
      >
        {cancelling ? 'Stopping' : 'Stop'}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent size="sm">
          <DialogHeader>
            <DialogTitle>Stop planning this trip?</DialogTitle>
            <DialogDescription>
              The run ends where it is. Steps that already finished are kept, and anything not yet booked will not be
              booked.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="secondary" onClick={() => setOpen(false)} autoFocus>
              Keep planning
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                setOpen(false);
                onCancel();
              }}
            >
              Stop the run
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

interface HeaderProps {
  workflow: Workflow;
  request: TripFields | null;
  status: WorkflowStatus | 'streaming';
  awaitingApproval?: boolean;
  /** Show the Stop button (only while the run is live). */
  stoppable?: boolean;
  onCancel?: () => void;
  cancelling?: boolean;
}

export function TripHeader({
  workflow,
  request,
  status,
  awaitingApproval,
  stoppable,
  onCancel,
  cancelling = false,
}: HeaderProps) {
  const nights = request ? daysBetween(request.departDate, request.returnDate) : null;
  const style = STYLE_INFO[toTravelStyle(workflow.style ?? request?.style)];

  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
      <div className="min-w-0 flex-1 basis-80">
        <p className="font-mono text-2xs uppercase tracking-widest text-fg-3">Trip</p>
        {request ? (
          <>
            <h1 className="mt-2 font-display text-[2.25rem] font-medium leading-[1.05] tracking-tight text-fg sm:text-5xl">
              {request.origin}
              <span className="px-2.5 font-normal italic text-fg-3 sm:px-3">to</span>
              {request.destination}
            </h1>
            <ul className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
              <Meta icon={CalendarDays}>
                {formatDateRange(request.departDate, request.returnDate)}
                {nights ? `, ${pluralize(nights, 'night')}` : ''}
              </Meta>
              <Meta icon={Users}>{pluralize(request.travellers, 'traveller')}</Meta>
              <Meta icon={Wallet}>{formatMoney(request.budget, request.currency)} budget</Meta>
              <Meta icon={style.icon}>
                <span data-testid="trip-style">
                  <span className="sr-only">Travel style: </span>
                  {style.label}
                </span>
              </Meta>
            </ul>
            {request.interests.length > 0 ? (
              <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Interests">
                {request.interests.slice(0, 5).map((interest) => (
                  <li key={interest}>
                    <Badge tone="neutral" variant="outline">
                      {interest}
                    </Badge>
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : (
          <>
            <h1 className="mt-2 line-clamp-3 font-display text-2xl font-medium leading-snug tracking-tight text-fg sm:text-3xl">
              {workflow.goal || workflow.user_request}
            </h1>
            {workflow.goal && workflow.goal !== workflow.user_request ? (
              <p className="mt-3 line-clamp-3 max-w-prose text-sm leading-6 text-fg-3">
                &ldquo;{workflow.user_request}&rdquo;
              </p>
            ) : null}
          </>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-3 pt-1">
        <StatusBadge status={status} awaitingApproval={awaitingApproval} cancelling={cancelling} />
        {stoppable && onCancel ? <StopControl onCancel={onCancel} cancelling={cancelling} /> : null}
      </div>
    </header>
  );
}
