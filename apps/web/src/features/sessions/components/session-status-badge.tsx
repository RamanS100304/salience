import { CircleDashed, CircleDot, Lock, type LucideIcon } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import type { SessionStatus } from '@/types/api';

import { SESSION_STATUS_LABELS } from '../schemas';

/**
 * A conversation's lifecycle state.
 *
 * Icon plus word plus hue, never hue alone — frontend invariant 6. The three
 * states are visually distinct in greyscale, which matters because a session
 * list is one of the things that ends up printed into a report.
 */
const STATUS_STYLE: Record<
  SessionStatus,
  { variant: 'outline' | 'default' | 'success'; icon: LucideIcon }
> = {
  DRAFT: { variant: 'outline', icon: CircleDashed },
  ACTIVE: { variant: 'success', icon: CircleDot },
  CLOSED: { variant: 'default', icon: Lock },
};

export function SessionStatusBadge({ status }: { status: SessionStatus }) {
  const { variant, icon: Icon } = STATUS_STYLE[status];

  return (
    <Badge variant={variant}>
      <Icon className="size-3" aria-hidden />
      {SESSION_STATUS_LABELS[status]}
    </Badge>
  );
}
