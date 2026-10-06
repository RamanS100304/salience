import { ShieldAlert } from 'lucide-react';

import { DECISION_SUPPORT_DISCLAIMER } from '@/lib/constants';
import { cn } from '@/lib/utils';

/**
 * The decision-support notice.
 *
 * Required on every analysis surface and in every export (§11, Ethics). It is a
 * component rather than copy-pasted text so the wording can never drift between
 * screens, and so a reviewer can grep for the places it is missing.
 *
 * `text` is for the wording the API serves in `GET /meta/vocabulary`, which is
 * the source of truth since the same sentence has to appear in every export.
 * Without it the constant — kept identical to the API's — is shown, so the
 * notice can never be absent because a request failed.
 */
export function DisclaimerBanner({ className, text }: { className?: string; text?: string }) {
  return (
    <div
      role="note"
      className={cn(
        'border-border bg-surface/60 flex items-start gap-3 rounded-lg border px-4 py-3',
        className,
      )}
    >
      <ShieldAlert className="text-risk-medium mt-0.5 size-4 shrink-0" aria-hidden />
      <p className="text-muted-foreground text-sm leading-relaxed">
        {text ?? DECISION_SUPPORT_DISCLAIMER}
      </p>
    </div>
  );
}
