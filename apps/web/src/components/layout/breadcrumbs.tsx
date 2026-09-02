'use client';

import { ChevronRight } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { buildBreadcrumbs } from '@/components/layout/nav-config';

/**
 * Where you are.
 *
 * Derived from the pathname rather than declared by each page, so a route is
 * correctly located the moment it exists and no page can forget to say where it
 * sits. The trail is a `<nav>` with an ordered list, which is what makes it
 * navigable rather than decorative, and the final crumb is marked
 * `aria-current="page"` instead of being rendered as a dead link.
 */
export function Breadcrumbs() {
  const pathname = usePathname();
  const crumbs = buildBreadcrumbs(pathname);

  if (crumbs.length === 0) return null;

  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1.5 text-sm">
        {crumbs.map((crumb, index) => (
          <li key={`${crumb.label}-${index}`} className="flex min-w-0 items-center gap-1.5">
            {index > 0 ? (
              <ChevronRight className="text-muted-foreground/60 size-3.5 shrink-0" aria-hidden />
            ) : null}

            {crumb.href ? (
              <Link
                href={crumb.href}
                className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/40 truncate rounded transition-colors focus-visible:outline-none focus-visible:ring-2"
              >
                {crumb.label}
              </Link>
            ) : (
              <span
                aria-current={crumb.current ? 'page' : undefined}
                className={
                  crumb.current
                    ? 'text-foreground truncate font-medium'
                    : 'text-muted-foreground truncate'
                }
              >
                {crumb.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
