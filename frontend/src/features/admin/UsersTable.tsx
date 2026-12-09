import { Search, UserX } from 'lucide-react';
import { useMemo, useState } from 'react';

import { errorMessage } from '@/api/client';
import { useAdminUsers, useUpdateUser } from '@/api/hooks';
import type { User } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { formatDate } from '@/lib/format';
import {
  Avatar,
  Badge,
  Button,
  Card,
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  EmptyState,
  ErrorState,
  Input,
  Skeleton,
  Switch,
  toast,
} from '@/ui';

type Change = { user: User; kind: 'role'; next: 'admin' | 'user' } | { user: User; kind: 'active'; next: boolean };

function describe(change: Change): { title: string; body: string; confirm: string; danger: boolean } {
  const name = change.user.name;
  if (change.kind === 'role') {
    return change.next === 'admin'
      ? {
          title: `Make ${name} an administrator?`,
          body: 'They will be able to see every user, the audit log and system health, and change other accounts.',
          confirm: 'Make administrator',
          danger: false,
        }
      : {
          title: `Remove ${name}'s admin access?`,
          body: 'They keep their account and trips but lose access to this page and its controls.',
          confirm: 'Remove admin access',
          danger: true,
        };
  }
  return change.next
    ? {
        title: `Reactivate ${name}?`,
        body: 'They will be able to sign in again.',
        confirm: 'Reactivate',
        danger: false,
      }
    : {
        title: `Deactivate ${name}?`,
        body: 'They will not be able to sign in until you reactivate the account. Their trips are kept.',
        confirm: 'Deactivate',
        danger: true,
      };
}

const cell = 'max-md:flex max-md:items-center max-md:justify-between max-md:gap-3 md:table-cell md:px-3 md:py-3.5 lg:px-4';

/** "15 Nov 2026": short enough for a tablet column. */
function joined(iso: string | null | undefined): string {
  return iso ? `${formatDate(iso, 'short')} ${iso.slice(0, 4)}` : '—';
}
const label = 'font-mono text-2xs uppercase tracking-wider text-fg-3 md:hidden';

export function UsersTable() {
  const { user: me } = useAuth();
  const users = useAdminUsers();
  const update = useUpdateUser();
  const [query, setQuery] = useState('');
  const [pending, setPending] = useState<Change | null>(null);

  const list = users.data ?? [];
  const adminCount = list.filter((u) => u.role === 'admin' && u.is_active).length;

  const visible = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return list.filter((u) => words.every((w) => `${u.name} ${u.email} ${u.role}`.toLowerCase().includes(w)));
  }, [list, query]);

  async function confirm() {
    if (!pending) return;
    const changes = pending.kind === 'role' ? { role: pending.next } : { is_active: pending.next };
    try {
      await update.mutateAsync({ userId: pending.user.user_id, changes });
      toast.success('Account updated', { description: describe(pending).title.replace(/\?$/, '') });
      setPending(null);
    } catch (error) {
      setPending(null);
      toast.error('Could not update the account', { description: errorMessage(error) });
    }
  }

  if (users.isLoading) {
    return (
      <Card className="space-y-3 p-5" role="status" aria-label="Loading users">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-12 w-full" />
        ))}
      </Card>
    );
  }
  if (users.isError) return <ErrorState error={users.error} onRetry={() => void users.refetch()} />;
  if (list.length === 0) {
    return <EmptyState icon={<UserX aria-hidden className="size-6" />} title="No users yet" description="Accounts appear here once people register." />;
  }

  const pendingText = pending ? describe(pending) : null;

  return (
    <div className="space-y-4">
      <Input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search by name, email or role"
        aria-label="Search users"
        leftIcon={<Search aria-hidden className="size-4" />}
        className="sm:max-w-sm"
      />

      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-sm max-md:block">
          <caption className="sr-only">Users, with controls for role and access</caption>
          <thead className="border-b border-line/10 bg-surface-2/50 max-md:sr-only">
            <tr>
              {['User', 'Administrator', 'Active', 'Joined'].map((h) => (
                <th key={h} scope="col" className="px-4 py-3 font-mono text-2xs font-medium uppercase tracking-wider text-fg-3">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line/10 max-md:block">
            {visible.map((u) => {
              const self = u.user_id === me?.user_id;
              const lastAdmin = u.role === 'admin' && u.is_active && adminCount <= 1;
              const roleLocked = self || lastAdmin;
              const activeLocked = self || lastAdmin;
              const why = self
                ? 'You cannot change your own account.'
                : lastAdmin
                  ? 'At least one active administrator is needed.'
                  : undefined;
              return (
                <tr key={u.user_id} data-user={u.email} className="max-md:block max-md:space-y-3 max-md:p-4">
                  <th scope="row" className="font-normal max-md:block md:px-4 md:py-3.5">
                    <div className="flex items-center gap-3">
                      <Avatar name={u.name} size="md" />
                      <div className="min-w-0">
                        <p className="flex items-center gap-2 truncate font-medium text-fg">
                          {u.name}
                          {self ? <Badge tone="neutral" variant="outline">You</Badge> : null}
                        </p>
                        <p className="truncate text-[13px] text-fg-3">{u.email}</p>
                      </div>
                    </div>
                  </th>
                  <td className={cell}>
                    <span className={label}>Administrator</span>
                    <span className="flex items-center gap-2.5">
                      <Switch
                        checked={u.role === 'admin'}
                        disabled={roleLocked}
                        onCheckedChange={(checked) =>
                          setPending({ user: u, kind: 'role', next: checked ? 'admin' : 'user' })
                        }
                        aria-label={`Administrator access for ${u.name}`}
                      />
                      <span className="text-[13px] text-fg-3 md:sr-only lg:not-sr-only">
                        {u.role === 'admin' ? 'Admin' : 'Traveller'}
                        {why ? <span className="sr-only">. {why}</span> : null}
                      </span>
                    </span>
                  </td>
                  <td className={cell}>
                    <span className={label}>Active</span>
                    <span className="flex items-center gap-2.5">
                      <Switch
                        checked={u.is_active}
                        disabled={activeLocked}
                        onCheckedChange={(checked) => setPending({ user: u, kind: 'active', next: checked })}
                        aria-label={`Account active for ${u.name}`}
                      />
                      <span className="text-[13px] text-fg-3 md:sr-only lg:not-sr-only">{u.is_active ? 'Active' : 'Deactivated'}</span>
                    </span>
                  </td>
                  <td className={cell}>
                    <span className={label}>Joined</span>
                    <span className="font-mono text-xs text-fg-2">{joined(u.created_at)}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {visible.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-fg-3">No user matches “{query}”.</p>
        ) : null}
      </Card>
      <p className="text-[13px] text-fg-3">
        You cannot change your own account, and the last active administrator is locked, so nobody can lock the team out.
      </p>

      <Dialog open={pending !== null} onOpenChange={(open) => !open && setPending(null)}>
        <DialogContent size="sm">
          <DialogHeader>
            <DialogTitle>{pendingText?.title}</DialogTitle>
            <DialogDescription>{pendingText?.body}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="ghost">Cancel</Button>
            </DialogClose>
            <Button
              variant={pendingText?.danger ? 'danger' : 'primary'}
              loading={update.isPending}
              onClick={() => void confirm()}
            >
              {pendingText?.confirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
