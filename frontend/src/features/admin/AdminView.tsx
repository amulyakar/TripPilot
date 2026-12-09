import { Lock } from 'lucide-react';
import { Link } from 'react-router-dom';

import { useAdminUsers } from '@/api/hooks';
import { useAuth } from '@/auth/AuthContext';
import { Button, EmptyState, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from '@/ui';

import { isForbidden } from './admin';
import { AuditLog } from './AuditLog';
import { HealthStrip } from './HealthStrip';
import { UsersTable } from './UsersTable';

function AdminsOnly() {
  return (
    <EmptyState
      icon={<Lock aria-hidden className="size-6" />}
      title="This page is for administrators"
      description="Your account does not have admin access. If you think it should, ask an administrator to turn it on."
      action={
        <Button asChild variant="outline">
          <Link to="/">Back to planning</Link>
        </Button>
      }
    />
  );
}

/** The admin console body. Not an admin, or a 403 from the server, shows a calm explanation instead of a broken page. */
export function AdminView() {
  const { user, loading } = useAuth();

  if (loading) return <Skeleton className="h-64 w-full" />;
  if (user?.role !== 'admin') return <AdminsOnly />;
  return <AdminConsole />;
}

function AdminConsole() {
  // The users list is the page's anchor: a 403 here means the role was withdrawn.
  const users = useAdminUsers();
  if (isForbidden(users.error)) return <AdminsOnly />;

  return (
    <div className="space-y-8">
      <HealthStrip />
      <Tabs defaultValue="users">
        <TabsList aria-label="Admin sections">
          <TabsTrigger value="users">
            Users{users.data ? <span className="ml-2 font-mono text-2xs text-fg-3">{users.data.length}</span> : null}
          </TabsTrigger>
          <TabsTrigger value="audit">Audit log</TabsTrigger>
        </TabsList>
        <TabsContent value="users" className="pt-6">
          <UsersTable />
        </TabsContent>
        <TabsContent value="audit" className="pt-6">
          <AuditLog />
        </TabsContent>
      </Tabs>
    </div>
  );
}
