'use client';

import { UsersRound } from 'lucide-react';
import { useSearchParams } from 'next/navigation';

import { DataTable, type DataTableColumn } from '@/components/shared/data-table';
import { EmptyState } from '@/components/shared/empty-state';
import { Badge } from '@/components/ui/badge';
import { useReaderTimeZone } from '@/components/layout/reader-time-zone';
import { formatDate, formatNumber } from '@/lib/format';
import { readSearch } from '@/lib/table/search-params';
import type { Person, PersonPage } from '@/types/api';

import { DEFAULT_PERSON_SORT, formatAgeBand } from '../schemas';
import { NewPersonButton } from './new-person-button';
import { PersonRowActions } from './person-row-actions';
import { PersonSearch } from './person-search';

/**
 * The subject list.
 *
 * The data arrives already paginated, sorted and filtered by the server — this
 * component renders the page it was handed and writes the URL for the next one.
 * That division is what lets one table sit in front of an API that does the
 * work, and it is why there is no client-side sort here to disagree with the
 * server's.
 *
 * `canWrite` is a courtesy, not a control: it removes the actions column for a
 * Reviewer, whose every write would be refused with a 403 anyway. The API
 * decides, and the row-level policy behind it decides again.
 */
interface PersonsTableProps {
  page: PersonPage;
  canWrite: boolean;
}

export function PersonsTable({ page, canWrite }: PersonsTableProps) {
  const timeZone = useReaderTimeZone();
  const searchParams = useSearchParams();
  const search = readSearch(searchParams);

  const columns: DataTableColumn<Person>[] = [
    {
      id: 'code',
      header: 'Code',
      sortKey: 'code',
      pinned: true,
      cell: (person) => person.code,
    },
    {
      id: 'description',
      header: 'Description',
      cell: (person) =>
        person.description ? (
          <span className="text-muted-foreground line-clamp-1 max-w-md">{person.description}</span>
        ) : (
          <span className="text-muted-foreground/60">—</span>
        ),
    },
    {
      id: 'age_band',
      header: 'Age band',
      width: 'w-36',
      cell: (person) =>
        person.age_band ? (
          <Badge variant="outline">{formatAgeBand(person.age_band)}</Badge>
        ) : (
          <span className="text-muted-foreground/60">—</span>
        ),
    },
    {
      id: 'session_count',
      header: 'Conversations',
      align: 'right',
      width: 'w-32',
      cellClassName: 'tabular-nums',
      cell: (person) => formatNumber(person.session_count),
    },
    {
      id: 'message_count',
      header: 'Messages',
      align: 'right',
      width: 'w-28',
      cellClassName: 'tabular-nums',
      cell: (person) => formatNumber(person.message_count),
    },
    {
      id: 'created_at',
      header: 'Created',
      sortKey: 'created_at',
      width: 'w-36',
      cell: (person) => (
        <span className="text-muted-foreground">{formatDate(person.created_at, timeZone)}</span>
      ),
    },
    {
      id: 'updated_at',
      header: 'Updated',
      sortKey: 'updated_at',
      width: 'w-36',
      defaultHidden: true,
      cell: (person) => (
        <span className="text-muted-foreground">{formatDate(person.updated_at, timeZone)}</span>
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
      cell: (person) => <PersonRowActions person={person} />,
    });
  }

  return (
    <DataTable
      columns={columns}
      rows={page.items}
      rowKey={(person) => person.id}
      rowHref={(person) => `/persons/${person.id}`}
      caption="Subjects, with their conversation and message counts"
      total={page.meta.total_items}
      defaultSort={DEFAULT_PERSON_SORT}
      toolbar={<PersonSearch />}
      empty={
        search ? (
          // "Nothing matched" and "there is nothing" are different facts, and
          // offering a create button to someone who is searching answers a
          // question they did not ask.
          <EmptyState
            icon={UsersRound}
            title={`No person matches “${search}”`}
            description="Search covers the code and the description. Try a shorter term, or clear the search to see everything."
          />
        ) : (
          <EmptyState
            icon={UsersRound}
            title="No subjects yet"
            description="A subject is a pseudonymous person whose conversations you analyse. Create one to start recording sessions against it."
            action={canWrite ? <NewPersonButton label="Create the first subject" /> : undefined}
            footer={
              canWrite
                ? undefined
                : 'Your role can read subjects but not create them. Ask a researcher or an administrator to add one.'
            }
          />
        )
      }
    />
  );
}
