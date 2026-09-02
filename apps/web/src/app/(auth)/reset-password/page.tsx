import { AlertTriangle } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { ResetPasswordForm } from '@/features/auth/components/reset-password-form';

export const metadata: Metadata = { title: 'Choose a new password' };

export default async function ResetPasswordPage({
  searchParams,
}: {
  searchParams: Promise<{ token?: string }>;
}) {
  const { token } = await searchParams;

  // A missing token means the link was truncated by a mail client, or someone
  // arrived here directly. Say so, and offer the one action that helps.
  if (!token) {
    return (
      <div className="space-y-6">
        <header className="space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight">This link is incomplete</h1>
        </header>

        <Alert variant="destructive">
          <AlertTriangle aria-hidden />
          <AlertDescription>
            The reset link is missing its token. Mail clients sometimes break long links across
            lines — request a fresh one and open it in a single click.
          </AlertDescription>
        </Alert>

        <Button asChild className="w-full">
          <Link href="/forgot-password">Request a new link</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Choose a new password</h1>
        <p className="text-muted-foreground text-sm">
          This link works once and expires 30 minutes after it was requested.
        </p>
      </header>

      <ResetPasswordForm token={token} />
    </div>
  );
}
