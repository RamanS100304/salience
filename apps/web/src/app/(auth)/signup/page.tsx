import type { Metadata } from 'next';
import Link from 'next/link';

import { SignupForm } from '@/features/auth/components/signup-form';

export const metadata: Metadata = { title: 'Create an account' };

export default function SignupPage() {
  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
        <p className="text-muted-foreground text-sm">
          A minute to set up. No credit card, no trial.
        </p>
      </header>

      <SignupForm />

      <p className="text-muted-foreground text-sm">
        Already have an account?{' '}
        <Link
          href="/login"
          className="text-foreground underline-offset-4 transition-colors hover:underline"
        >
          Sign in
        </Link>
      </p>
    </div>
  );
}
