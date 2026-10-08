import { Card, CardContent } from '@/components/ui/card';
import { formatDateTime, formatNumber } from '@/lib/format';
import type { Person } from '@/types/api';

import { formatAgeBand } from '../schemas';

/**
 * Everything recorded about a person, on one card.
 *
 * A server component: it renders text and holds no state, so making it a client
 * component would ship JavaScript to display a definition list.
 *
 * It is a `<dl>` rather than a grid of divs because that is what it is — a set
 * of labelled values — and a screen reader then reads "Age band, 25 to 34"
 * instead of two unrelated strings.
 */
export function PersonFacts({ person, timeZone }: { person: Person; timeZone: string }) {
  const attributes = Object.entries(person.attributes ?? {});

  return (
    <Card>
      <CardContent className="p-6">
        <dl className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <Fact label="Age band" value={formatAgeBand(person.age_band)} />
          <Fact label="Conversations" value={formatNumber(person.session_count)} />
          <Fact label="Messages" value={formatNumber(person.message_count)} />
          <Fact label="Created" value={formatDateTime(person.created_at, timeZone)} />
        </dl>

        {person.description ? (
          <div className="border-border mt-6 border-t pt-6">
            <dt className="text-muted-foreground text-xs font-medium uppercase tracking-wider">
              Description
            </dt>
            <dd className="mt-2 whitespace-pre-wrap text-sm leading-relaxed">
              {person.description}
            </dd>
          </div>
        ) : null}

        {attributes.length > 0 ? (
          <div className="border-border mt-6 border-t pt-6">
            <p className="text-muted-foreground text-xs font-medium uppercase tracking-wider">
              Attributes
            </p>
            <dl className="mt-3 flex flex-wrap gap-2">
              {attributes.map(([key, value]) => (
                <div
                  key={key}
                  className="border-border bg-surface/60 flex items-baseline gap-2 rounded-lg border px-2.5 py-1"
                >
                  <dt className="text-muted-foreground text-xs">{key}</dt>
                  <dd className="text-xs font-medium">
                    {typeof value === 'string' ? value : JSON.stringify(value)}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-muted-foreground text-xs font-medium uppercase tracking-wider">
        {label}
      </dt>
      <dd className="mt-1.5 text-sm font-medium tabular-nums">{value}</dd>
    </div>
  );
}
