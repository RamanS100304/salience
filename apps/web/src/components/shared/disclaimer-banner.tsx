import { ShieldAlert } from 'lucide-react';

import { DECISION_SUPPORT_DISCLAIMER } from '@/lib/constants';
import { cn } from '@/lib/utils';

/**
 * The decision-support notice.
 *
 * Required on every analysis surface and in every export (§11, Ethics). It is a
 * component rather than copy-pasted text so the wording can never drift between
 * screens, and so a reviewer can grep for the places it is missing.
 */
export function DisclaimerBanner({ className }: { className?: string }) {
  return (
    <div
      role="note"
      className={cn(
        'border-border bg-surface/60 flex items-start gap-3 rounded-lg border px-4 py-3',
        className,
      )}
    >
      <ShieldAlert className="text-risk-medium mt-0.5 size-4 shrink-0" aria-hidden />
      <p className="text-muted-foreground text-sm leading-relaxed">{DECISION_SUPPORT_DISCLAIMER}</p>
    </div>
  );
}
