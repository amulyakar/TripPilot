import { Laptop, LogOut, MonitorOff, Smartphone } from 'lucide-react';
import { useMemo, useState } from 'react';

import { errorMessage } from '@/api/client';
import { formatRelative } from '@/lib/format';
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Skeleton,
  toast,
} from '@/ui';

import {
  describeDevice,
  useRevokeOtherSessions,
  useRevokeSession,
  useSessions,
  type Session,
} from './account';

function isPhone(session: Session): boolean {
  return /android|ios|iphone|ipad/i.test(`${session.device.os ?? ''} ${session.device.user_agent ?? ''}`);
}

function lastSeen(session: Session): string {
  return session.current ? 'Active now' : `Last active ${formatRelative(session.last_seen_at)}`;
}

function SessionRow({
  session,
  busy,
  onSignOut,
}: {
  session: Session;
  busy: boolean;
  onSignOut: (session: Session) => void;
}) {
  const Icon = isPhone(session) ? Smartphone : Laptop;
  const name = describeDevice(session.device);
  return (
    <li className="flex items-center gap-4 py-4 first:pt-0 last:pb-0" data-session={session.session_id}>
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-md bg-surface-2 text-fg-2 ring-1 ring-line/15">
        <Icon className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium text-fg">
          {name}
          {session.current ? (
            <Badge tone="success" dot>
              This device
            </Badge>
          ) : null}
        </p>
        <p className="mt-0.5 text-[13px] text-fg-3">
          {lastSeen(session)}
          {session.device.ip ? (
            <>
              {' · '}
              <span className="font-mono text-xs">{session.device.ip}</span>
            </>
          ) : null}
        </p>
        {session.created_at ? (
          <p className="text-[13px] text-fg-3">Signed in {formatRelative(session.created_at)}</p>
        ) : null}
      </div>
      {!session.current ? (
        <Button
          variant="outline"
          size="sm"
          loading={busy}
          leftIcon={<LogOut aria-hidden className="size-4" />}
          aria-label={`Sign out ${name}`}
          onClick={() => onSignOut(session)}
        >
          Sign out
        </Button>
      ) : null}
    </li>
  );
}

/**
 * The devices signed in to this account. Every state is calm: if the server has
 * no session endpoints yet the card says so quietly instead of showing an error.
 */
export function SessionsCard() {
  const sessions = useSessions();
  const revoke = useRevokeSession();
  const revokeOthers = useRevokeOtherSessions();
  const [confirming, setConfirming] = useState(false);

  const items = useMemo(
    () =>
      [...(sessions.data ?? [])].sort((a, b) => {
        if (a.current !== b.current) return a.current ? -1 : 1;
        return Date.parse(b.last_seen_at ?? '') - Date.parse(a.last_seen_at ?? '');
      }),
    [sessions.data],
  );
  const others = items.filter((s) => !s.current);

  async function signOut(session: Session) {
    try {
      await revoke.mutateAsync(session.session_id);
      toast.success('Device signed out', { description: describeDevice(session.device) });
    } catch (error) {
      toast.error('Could not sign that device out', { description: errorMessage(error) });
    }
  }

  async function signOutOthers() {
    try {
      const count = await revokeOthers.mutateAsync();
      setConfirming(false);
      toast.success(count === 1 ? 'Signed out 1 other device' : `Signed out ${count} other devices`);
    } catch (error) {
      toast.error('Could not sign the other devices out', { description: errorMessage(error) });
    }
  }

  return (
    <Card data-testid="sessions-card">
      <CardHeader className="flex-row items-start justify-between gap-4">
        <div className="space-y-1.5">
          <CardTitle>Signed-in devices</CardTitle>
          <CardDescription>Where your account is open right now. Sign out any you do not recognise.</CardDescription>
        </div>
        {others.length > 0 ? (
          <Button variant="outline" size="sm" onClick={() => setConfirming(true)} className="shrink-0">
            Sign out everywhere else
          </Button>
        ) : null}
      </CardHeader>

      <CardContent>
        {sessions.isLoading ? (
          <div className="space-y-4" role="status" aria-label="Loading signed-in devices">
            {Array.from({ length: 2 }, (_, i) => (
              <div key={i} className="flex items-center gap-4" aria-hidden>
                <Skeleton className="size-10 shrink-0" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-4 w-40" />
                  <Skeleton className="h-4 w-56" />
                </div>
              </div>
            ))}
          </div>
        ) : sessions.isError ? (
          <div className="flex items-start gap-3 rounded-md border border-line/15 bg-surface-2/40 p-4">
            <MonitorOff aria-hidden className="mt-0.5 size-5 shrink-0 text-fg-3" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-fg">Device list not available</p>
              <p className="mt-0.5 text-[13px] text-fg-3">
                This server cannot list signed-in devices right now. Your account is unaffected.
              </p>
              <Button variant="link" className="mt-2 text-[13px]" onClick={() => void sessions.refetch()}>
                Try again
              </Button>
            </div>
          </div>
        ) : items.length === 0 ? (
          <p className="text-sm text-fg-3">No signed-in devices to show.</p>
        ) : (
          <ul className="divide-y divide-line/10" aria-label="Signed-in devices">
            {items.map((session) => (
              <SessionRow
                key={session.session_id}
                session={session}
                busy={revoke.isPending && revoke.variables === session.session_id}
                onSignOut={signOut}
              />
            ))}
          </ul>
        )}
      </CardContent>

      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent size="sm">
          <DialogHeader>
            <DialogTitle>Sign out of every other device?</DialogTitle>
            <DialogDescription>
              {others.length === 1 ? '1 device' : `${others.length} devices`} will need to sign in again. This device stays
              signed in.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="ghost">Cancel</Button>
            </DialogClose>
            <Button variant="danger" loading={revokeOthers.isPending} onClick={() => void signOutOthers()}>
              Yes, sign them out
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
