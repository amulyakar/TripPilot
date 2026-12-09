import { LogOut } from 'lucide-react';
import { useNavigate } from 'react-router-dom';

import { useAuth } from '@/auth/AuthContext';
import { formatDate } from '@/lib/format';
import { Avatar, Badge, Button, Card, Skeleton } from '@/ui';

/** Who is signed in. Name, email and role come from the session; nothing here is editable. */
export function ProfileCard() {
  const { user, loading, logout } = useAuth();
  const navigate = useNavigate();

  if (loading || !user) {
    return (
      <Card className="flex items-center gap-4 p-5 sm:p-6" role="status" aria-label="Loading your profile">
        <Skeleton className="size-14 rounded-full" />
        <div className="flex-1 space-y-2">
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-4 w-56" />
        </div>
      </Card>
    );
  }

  return (
    <Card className="flex flex-col gap-5 p-5 sm:p-6">
      <div className="flex items-center gap-4">
        <Avatar name={user.name} size="lg" />
        <div className="min-w-0">
          <h2 className="truncate font-display text-2xl leading-tight text-fg">{user.name}</h2>
          <p className="truncate text-sm text-fg-2">{user.email}</p>
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-4 border-t border-line/10 pt-4 text-sm">
        <div>
          <dt className="font-mono text-2xs uppercase tracking-wider text-fg-3">Role</dt>
          <dd className="mt-1">
            <Badge tone={user.role === 'admin' ? 'brand' : 'neutral'}>
              {user.role === 'admin' ? 'Administrator' : 'Traveller'}
            </Badge>
          </dd>
        </div>
        <div>
          <dt className="font-mono text-2xs uppercase tracking-wider text-fg-3">Member since</dt>
          <dd className="mt-1 text-fg-2">{user.created_at ? formatDate(user.created_at, 'long') : '—'}</dd>
        </div>
      </dl>

      <Button
        variant="outline"
        size="sm"
        className="self-start"
        leftIcon={<LogOut aria-hidden className="size-4" />}
        onClick={async () => {
          await logout();
          navigate('/login', { replace: true });
        }}
      >
        Sign out
      </Button>
    </Card>
  );
}
