import { Activity, ShieldCheck, Sparkles } from 'lucide-react';
import Link from 'next/link';

import { APP_NAME, DECISION_SUPPORT_DISCLAIMER } from '@/lib/constants';

/**
 * The authentication shell.
 *
 * Split screen: a brand panel that carries the product's promise, and a form
 * column that carries nothing but the form. The panel collapses below `lg`,
 * because on a phone the form is the only thing that matters.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      {/* Brand panel */}
      <aside className="border-border relative hidden overflow-hidden border-r lg:flex lg:flex-col lg:justify-between lg:p-12">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(50rem_35rem_at_20%_0%,hsl(var(--primary)/0.18),transparent),radial-gradient(35rem_25rem_at_80%_90%,hsl(var(--emotion-despair)/0.12),transparent)]"
        />

        <Link
          href="/"
          className="relative inline-flex items-center gap-2 text-sm font-medium tracking-tight"
        >
          <span className="border-border bg-surface flex size-7 items-center justify-center rounded-lg border">
            <Activity className="text-primary size-3.5" aria-hidden />
          </span>
          {APP_NAME}
        </Link>

        <div className="relative max-w-md space-y-8">
          <h2 className="text-gradient text-balance text-3xl font-semibold leading-tight tracking-tight">
            Every prediction, explained word by word.
          </h2>

          <ul className="space-y-5">
            <li className="flex gap-3">
              <Sparkles className="text-primary mt-0.5 size-4 shrink-0" aria-hidden />
              <p className="text-muted-foreground text-sm leading-relaxed">
                Distress and emotion signals with per-word attribution, attributed to a named,
                versioned model.
              </p>
            </li>
            <li className="flex gap-3">
              <ShieldCheck className="text-primary mt-0.5 size-4 shrink-0" aria-hidden />
              <p className="text-muted-foreground text-sm leading-relaxed">
                Subjects are pseudonymous by schema. There is no name, email, or contact field
                anywhere in the database.
              </p>
            </li>
          </ul>
        </div>

        <p className="text-fg-subtle text-muted-foreground relative max-w-md text-xs leading-relaxed">
          {DECISION_SUPPORT_DISCLAIMER}
        </p>
      </aside>

      {/* Form column */}
      <main className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">{children}</div>
      </main>
    </div>
  );
}
