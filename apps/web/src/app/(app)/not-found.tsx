import { ArrowLeft, FileQuestion } from 'lucide-react';
import Link from 'next/link';

import { EmptyState } from '@/components/shared/empty-state';
import { Button } from '@/components/ui/button';

/**
 * A missing page inside the application.
 *
 * Rendered within the shell so navigation survives — the user is one click from
 * somewhere real rather than ejected to a bare 404.
 */
export default function AppNotFound() {
  return (
    <EmptyState
      icon={FileQuestion}
      title="Page not found"
      description="That page does not exist, or your role does not give you access to it."
      action={
        <Button asChild variant="outline">
          <Link href="/dashboard">
            <ArrowLeft aria-hidden />
            Back to the dashboard
          </Link>
        </Button>
      }
    />
  );
}
