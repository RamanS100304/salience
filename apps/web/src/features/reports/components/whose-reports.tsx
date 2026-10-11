import Link from 'next/link';

import { cn } from '@/lib/utils';

/**
 * An Admin's switch between their own reports and everyone's (ADR-072).
 *
 * Links, so the view can be opened in a new tab and works with JavaScript off.
 * They stuck 9 times in 40 while the table below them sat in a `<Suspense>`
 * boundary, and 0 in 80 without one (M7, ADR-074).
 */
export function WhoseReports({ everyone }: { everyone: boolean }) {
  const options = [
    { label: 'Mine', href: '/reports', active: !everyone },
    { label: 'Everyone’s', href: '/reports?everyone=true', active: everyone },
  ];
  return (
    <nav aria-label="Whose reports" className="border-border flex rounded-lg border p-0.5">
      {options.map((option) => (
        <Link
          key={option.label}
          href={option.href}
          aria-current={option.active ? 'page' : undefined}
          className={cn(
            'rounded-md px-3 py-1 text-sm transition-colors',
            option.active
              ? 'bg-accent text-accent-foreground font-medium'
              : 'text-muted-foreground hover:text-foreground',
          )}
        >
          {option.label}
        </Link>
      ))}
    </nav>
  );
}
