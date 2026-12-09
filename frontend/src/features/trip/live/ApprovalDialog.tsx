/**
 * The booking approval.
 *
 * The backend parks the booking step on a Future until the person decides, and
 * denies on its own after 300 seconds, so this dialog is the only gate between
 * a plan and a (sandbox) booking. It therefore cannot be closed by Escape, a
 * click outside or a corner button: the only exits are Approve and Deny, and the
 * clock running out.
 */

import { Check, Timer } from 'lucide-react';
import { useReducedMotion } from 'motion/react';
import { useState } from 'react';

import type { ApprovalRequest } from '@/api/types';
import { cn } from '@/lib/cn';
import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Stamp,
} from '@/ui';

import { friendlyDates } from './text';
import { formatClockElapsed, parseTs } from './time';

/** The backend's auto-deny window, in seconds. */
export const APPROVAL_WINDOW_SECONDS = 300;

/**
 * Milliseconds left before the approval is denied for lack of an answer.
 * Clamped to the window, so a browser clock that runs ahead of the server's does
 * not show more time than exists, and never below zero.
 */
export function approvalRemainingMs(createdAt: string | null | undefined, now: number): number {
  const window = APPROVAL_WINDOW_SECONDS * 1000;
  const created = parseTs(createdAt);
  if (created === null) return window;
  return Math.min(window, Math.max(0, created + window - now));
}

const SUMMARY_KEYS = ['flight', 'hotel', 'plan_total'] as const;

function asText(value: unknown): string {
  if (value === null || value === undefined) return 'none';
  if (typeof value === 'string') return friendlyDates(value);
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') return String(value);
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function labelFor(key: string): string {
  const text = key.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "True", true and "yes" all mean sandbox. */
export function isSandbox(args: Record<string, unknown>): boolean {
  const value = args.sandbox;
  if (typeof value === 'boolean') return value;
  if (typeof value === 'string') return ['true', 'yes', '1'].includes(value.trim().toLowerCase());
  return false;
}

interface Props {
  approval: ApprovalRequest | null;
  now: number;
  deciding: boolean;
  error: string | null;
  onDecide: (requestId: string, approved: boolean) => void;
}

export function ApprovalDialog({ approval, now, deciding, error, onDecide }: Props) {
  const reduce = useReducedMotion();
  const open = approval !== null;
  // Which button was pressed, so only that one shows the spinner.
  const [choice, setChoice] = useState<boolean | null>(null);
  const decide = (approved: boolean) => {
    if (!approval) return;
    setChoice(approved);
    onDecide(approval.request_id, approved);
  };

  const args = approval?.args ?? {};
  const known = SUMMARY_KEYS.filter((key) => args[key] !== undefined && args[key] !== null);
  const rows =
    known.length > 0
      ? known.map((key) => ({ key, label: key === 'plan_total' ? 'Plan total' : labelFor(key), value: asText(args[key]) }))
      : Object.entries(args)
          .filter(([key]) => key !== 'sandbox')
          .map(([key, value]) => ({ key, label: labelFor(key), value: asText(value) }));

  const remaining = approvalRemainingMs(approval?.created_at, now);
  const expired = open && remaining <= 0;
  const fraction = remaining / (APPROVAL_WINDOW_SECONDS * 1000);
  const sandbox = isSandbox(args);
  const total = rows.find((r) => r.key === 'plan_total');
  const others = rows.filter((r) => r.key !== 'plan_total');

  return (
    <Dialog open={open}>
      <DialogContent
        size="md"
        hideClose
        // A decision is required: Escape and outside clicks must not dismiss it.
        onEscapeKeyDown={(event) => event.preventDefault()}
        onPointerDownOutside={(event) => event.preventDefault()}
        onInteractOutside={(event) => event.preventDefault()}
        data-testid="approval-dialog"
      >
        <DialogHeader>
          <div className="mb-1 flex items-center gap-3">
            <p className="font-mono text-2xs uppercase tracking-widest text-fg-3">Approval needed</p>
            {sandbox ? <Stamp tone="brand">SANDBOX</Stamp> : null}
          </div>
          <DialogTitle>Ready to book your trip?</DialogTitle>
          <DialogDescription>
            {typeof args.action === 'string' && args.action
              ? `${args.action}. Nothing is booked until you approve.`
              : 'Nothing is booked until you approve.'}
          </DialogDescription>
        </DialogHeader>

        <dl className="divide-y divide-line/10 rounded-lg border border-line/15 bg-surface/60">
          {others.map((row) => (
            <div key={row.key} className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-4 px-4 py-3">
              <dt className="pt-0.5 font-mono text-[11px] uppercase tracking-wide text-fg-3">{row.label}</dt>
              <dd className="break-words text-sm leading-6 text-fg">{row.value}</dd>
            </div>
          ))}
          {total ? (
            <div className="flex items-baseline justify-between gap-4 px-4 py-3.5">
              <dt className="font-mono text-[11px] uppercase tracking-wide text-fg-3">{total.label}</dt>
              <dd className="tabular font-display text-3xl font-medium leading-none tracking-tight text-fg">
                {total.value}
              </dd>
            </div>
          ) : null}
        </dl>

        <p className={cn('mt-4 text-[13px] leading-5', sandbox ? 'text-fg-2' : 'text-warning')}>
          {sandbox
            ? 'This is a test booking in the provider sandboxes. No money moves, and the confirmation codes are not real tickets.'
            : 'This request is not marked as a sandbox booking. Check the details above before you approve.'}
        </p>

        <div className="mt-5" role="timer" aria-label="Time left to decide">
          <div className="flex items-center justify-between gap-3 text-[13px]">
            <span className="inline-flex items-center gap-1.5 text-fg-3">
              <Timer className="h-3.5 w-3.5" aria-hidden />
              {expired ? 'No answer in time' : 'Skips booking automatically in'}
            </span>
            <span className={cn('tabular font-mono text-sm', fraction < 0.2 ? 'text-warning' : 'text-fg')} data-testid="approval-countdown">
              {formatClockElapsed(remaining)}
            </span>
          </div>
          <div className="mt-2 h-1 overflow-hidden rounded-full bg-surface-3" aria-hidden>
            <div
              className={cn('h-full origin-left rounded-full', fraction < 0.2 ? 'bg-warning' : 'bg-brand')}
              style={{ width: `${Math.round(fraction * 1000) / 10}%`, transition: reduce ? 'none' : 'width 1s linear' }}
            />
          </div>
          {expired ? (
            <p className="mt-2 text-[13px] text-fg-3">The booking is being skipped. This closes in a moment.</p>
          ) : null}
        </div>

        {error ? (
          <p role="alert" className="mt-4 rounded-md bg-danger/10 px-3 py-2 text-[13px] leading-5 text-danger">
            {error}
          </p>
        ) : null}

        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => decide(false)}
            loading={deciding && choice === false}
            disabled={deciding || expired}
          >
            Deny
          </Button>
          <Button
            variant="primary"
            leftIcon={Check}
            onClick={() => decide(true)}
            loading={deciding && choice === true}
            disabled={deciding || expired}
          >
            Approve and book
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
