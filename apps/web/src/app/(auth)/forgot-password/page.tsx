import { ArrowLeft } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { ForgotPasswordForm } from '@/features/auth/components/forgot-password-form';

export const metadata: Metadata = { title: 'Reset your password' };

export default function ForgotPasswordPage() {
  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Reset your password</h1>
        <p className="text-muted-foreground text-sm">
          Enter your email and we&rsquo;ll send you a link to choose a new one.
        </p>
      </header>

      <ForgotPasswordForm />

      <Link
        href="/login"
        className="text-muted-foreground hover:text-foreground inline-flex items-center gap-2 text-sm underline-offset-4 transition-colors hover:underline"
      >
        <ArrowLeft className="size-3.5" aria-hidden />
        Back to sign in
      </Link>
    </div>
  );
}
