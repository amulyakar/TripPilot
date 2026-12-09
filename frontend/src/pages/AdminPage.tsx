import { PageContainer, PageHeader } from '@/app/PageHeader';
import { AdminView } from '@/features/admin/AdminView';

/** Admin: system health, users and the audit log. Administrators only; the router gates it and the view handles a 403. */
export default function AdminPage() {
  return (
    <PageContainer>
      <PageHeader
        eyebrow="Admins only"
        title="Admin"
        subtitle="How the system is doing, who has an account, and what has happened on it."
      />
      <AdminView />
    </PageContainer>
  );
}
