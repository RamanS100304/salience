'use client';

import { MessagesSquare } from 'lucide-react';
import { useSearchParams } from 'next/navigation';

import { DataTable, type DataTableColumn } from '@/components/shared/data-table';
import { EmptyState } from '@/components/shared/empty-state';
import { Badge } from '@/components/ui/badge';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { ConversationSession, ConversationSessionPage } from '@/types/api';

import {
  DEFAULT_SESSION_SORT,
  SESSION_CHANNEL_LABELS,
  SESSION_STATUS_PARAM,
  toSessionStatusFilter,
} from '../schemas';
import { NewSessionButton } from './new-session-button';
import { SessionRowActions } from './session-row-actions';
import { SessionStatusBadge } from './session-status-badge';
import { SessionStatusFilter } from './session-status-filter';

/**
 * A subject's conversations.
 *
 * `message_count` comes off the row rather than being counted here: it is
 * denormalised on the session and maintained under the same lock that allocates
 * sequence numbers, so it is authoritative and free to read (M3 §5.5). A count
 * derived on the client would be a second number that can disagree with it.
 */
interface SessionsTableProps {
  personId: string;
  page: ConversationSessionPage;
  canWrite: boolean;
}

export function SessionsTable({ personId, page, canWrite }: SessionsTableProps) {
  const timeZone = useReaderTimeZone();
  const searchParams = useSearchParams();
  const statusFilter = toSessionStatusFilter(searchParams.get(SESSION_STATUS_PARAM));

  const columns: DataTableColumn<ConversationSession>[] = [
    {
      id: 'title',
      header: 'Conversation',
      sortKey: 'title',
      pinned: true,
      cell: (session) => session.title,
    },
    {
      id: 'status',
      header: 'Status',
      width: 'w-32',
      cell: (session) => <SessionStatusBadge status={session.status} />,
    },
    {
      id: 'channel',
      header: 'Channel',
      width: 'w-32',
      cell: (session) => <Badge variant="outline">{SESSION_CHANNEL_LABELS[session.channel]}</Badge>,
    },
    {
      id: 'message_count',
      header: 'Messages',
      sortKey: 'message_count',
      align: 'right',
      width: 'w-24',
      cellClassName: 'tabular-nums',
      cell: (session) => formatNumber(session.message_count),
    },
    {
      id: 'started_at',
      header: 'Started',
      sortKey: 'started_at',
      width: 'w-44',
      cell: (session) => (
        <span className="text-muted-foreground">
          {formatDateTime(session.started_at, timeZone)}
        </span>
      ),
    },
    {
      id: 'ended_at',
      header: 'Ended',
      width: 'w-44',
      defaultHidden: true,
      cell: (session) =>
        session.ended_at ? (
          <span className="text-muted-foreground">
            {formatDateTime(session.ended_at, timeZone)}
          </span>
        ) : (
          <span className="text-muted-foreground/60">—</span>
        ),
    },
    {
      id: 'created_at',
      header: 'Created',
      sortKey: 'created_at',
      width: 'w-44',
      defaultHidden: true,
      cell: (session) => (
        <span className="text-muted-foreground">
          {formatDateTime(session.created_at, timeZone)}
        </span>
      ),
    },
  ];

  if (canWrite) {
    columns.push({
      id: 'actions',
      header: 'Actions',
      srOnlyHeader: true,
      pinned: true,
      align: 'right',
      width: 'w-14',
      cell: (session) => <SessionRowActions personId={personId} session={session} />,
    });
  }

  return (
    <DataTable
      columns={columns}
      rows={page.items}
      rowKey={(session) => session.id}
      rowHref={(session) => `/persons/${personId}/sessions/${session.id}`}
      caption="Conversations recorded against this subject"
      total={page.meta.total_items}
      defaultSort={DEFAULT_SESSION_SORT}
      toolbar={<SessionStatusFilter />}
      empty={
        statusFilter ? (
          <EmptyState
            icon={MessagesSquare}
            title="No conversation in that state"
            description="Clear the status filter to see every conversation recorded against this subject."
          />
        ) : (
          <EmptyState
            icon={MessagesSquare}
            title="No conversations yet"
            description="A conversation holds the turns of one session with this subject. Create one, then type its turns in or import a transcript."
            action={
              canWrite ? (
                <NewSessionButton personId={personId} label="Start the first conversation" />
              ) : undefined
            }
          />
        )
      }
    />
  );
}
