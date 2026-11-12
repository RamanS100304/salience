import {
  BarChart3,
  Cpu,
  FileText,
  LayoutDashboard,
  ScrollText,
  Search,
  Users,
  UsersRound,
  type LucideIcon,
} from 'lucide-react';

import type { Permission } from '@salience/contracts';

/**
 * The navigation model.
 *
 * One data structure, three consumers: the sidebar, the mobile drawer, and the
 * command palette. They are three renderings of the same list rather than three
 * lists, which is the only way they stay in agreement as modules land — a
 * destination added to a hand-written sidebar and forgotten in the palette is
 * the classic way navigation rots.
 *
 * `permission` is the same capability string the API enforces, resolved on the
 * server and delivered with the user (`GET /auth/me`). Hiding an item the user
 * cannot use is a courtesy, never a control: the API decides independently, and
 * every one of these routes is protected there too.
 */

export type NavStatus = 'ready' | 'planned';

export interface NavItem {
  href: string;
  label: string;
  /** One line, shown in the command palette and as the collapsed tooltip. */
  description: string;
  icon: LucideIcon;
  /** Hidden unless the signed-in user holds this capability. */
  permission?: Permission;
  status: NavStatus;
  /** The roadmap module that fills this destination in, e.g. "Module 3". */
  module?: string;
  /** Extra terms the command palette should match on. */
  keywords?: string[];
}

export interface NavSection {
  id: string;
  label: string;
  items: NavItem[];
}

export const NAV_SECTIONS: readonly NavSection[] = [
  {
    id: 'workspace',
    label: 'Workspace',
    items: [
      {
        href: '/dashboard',
        label: 'Dashboard',
        description: 'Conversation intelligence at a glance',
        icon: LayoutDashboard,
        status: 'ready',
        keywords: ['home', 'overview', 'kpi'],
      },
      {
        href: '/persons',
        label: 'People',
        description: 'Pseudonymous subjects and their conversations',
        icon: UsersRound,
        permission: 'person:read_own',
        status: 'ready',
        keywords: ['persons', 'subjects', 'conversations', 'sessions', 'messages'],
      },
      {
        href: '/search',
        label: 'Search',
        description: 'Find messages by words, risk, emotion, review and tags',
        icon: Search,
        permission: 'person:read_own',
        status: 'ready',
        keywords: ['find', 'filter', 'messages', 'words', 'tags', 'notes', 'awaiting review'],
      },
      {
        href: '/analytics',
        label: 'Analytics',
        description: 'Risk, emotion and confidence trends over time',
        icon: BarChart3,
        status: 'ready',
        keywords: ['charts', 'trends', 'distribution', 'metrics', 'heatmap', 'transitions'],
      },
      {
        href: '/reports',
        label: 'Reports',
        description: 'Generated PDF reports and their history',
        icon: FileText,
        permission: 'report:generate',
        status: 'ready',
        keywords: ['pdf', 'export', 'download', 'print'],
      },
    ],
  },
  {
    id: 'governance',
    label: 'Governance',
    items: [
      {
        href: '/settings/model',
        label: 'Model information',
        description: 'Active model versions, providers and metrics',
        icon: Cpu,
        permission: 'model:read',
        status: 'planned',
        module: 'Module 9',
        keywords: ['mentalbert', 'mock', 'version', 'provider'],
      },
      {
        href: '/settings/users',
        label: 'Users',
        description: 'Accounts, roles and access',
        icon: Users,
        permission: 'user:manage',
        status: 'planned',
        module: 'Module 9',
        keywords: ['admin', 'roles', 'permissions', 'accounts'],
      },
      {
        href: '/settings/audit',
        label: 'Audit log',
        description: 'Every mutation, attributable to an actor',
        icon: ScrollText,
        permission: 'audit:read',
        status: 'planned',
        module: 'Module 9',
        keywords: ['history', 'trail', 'security', 'events'],
      },
    ],
  },
];

/**
 * The sections a user may see, with unusable items removed.
 *
 * A section whose every item is hidden is dropped entirely, so a Reviewer does
 * not see an empty "Governance" heading — an empty group is a worse signal than
 * no group, because it advertises exactly what the user cannot reach.
 */
export function visibleSections(permissions: readonly Permission[]): NavSection[] {
  const granted = new Set(permissions);

  return NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter((item) => !item.permission || granted.has(item.permission)),
  })).filter((section) => section.items.length > 0);
}

/** Every visible item, flattened — what the command palette iterates. */
export function visibleItems(permissions: readonly Permission[]): NavItem[] {
  return visibleSections(permissions).flatMap((section) => section.items);
}

/**
 * Whether a navigation item is the one currently being viewed.
 *
 * Prefix matching, so `/persons/018f…/sessions/…` still highlights "People" —
 * but anchored on a segment boundary, so `/reports` never lights up for a
 * hypothetical `/reports-archive`.
 */
export function isActivePath(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

// ------------------------------------------------------------- breadcrumbs --

export interface Crumb {
  label: string;
  /** `null` for a path segment that groups routes but has no page of its own. */
  href: string | null;
  current: boolean;
}

/**
 * Labels for paths the navigation model does not describe.
 *
 * Kept beside the nav rather than inside it because breadcrumbs traverse
 * intermediate paths — `/settings` is a real breadcrumb but never a nav item,
 * because there is no page there.
 */
const PATH_LABELS: Record<string, { label: string; linkable: boolean }> = {
  '/dashboard': { label: 'Dashboard', linkable: true },
  '/persons': { label: 'People', linkable: true },
  '/analytics': { label: 'Analytics', linkable: true },
  '/reports': { label: 'Reports', linkable: true },
  '/search': { label: 'Search', linkable: true },
  '/account': { label: 'Account', linkable: true },
  '/settings': { label: 'Settings', linkable: false },
  '/settings/model': { label: 'Model information', linkable: true },
  '/settings/users': { label: 'Users', linkable: true },
  '/settings/audit': { label: 'Audit log', linkable: true },
};

/**
 * Labels for a path segment wherever it appears, when the full path cannot be
 * registered because it contains an identifier.
 *
 * `/persons/<uuid>/sessions/<uuid>` is the case that forced this: "sessions" is
 * a real segment of the URL, it groups routes rather than having a page of its
 * own, and no exact-path entry can name it because the id in front of it is
 * different for every subject. Without this the trail reads "Sessions" and links
 * to a route that does not exist.
 */
const SEGMENT_LABELS: Record<string, { label: string; linkable: boolean }> = {
  sessions: { label: 'Conversations', linkable: false },
};

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Turn an unrecognised segment into something readable.
 *
 * Identifiers get shortened rather than printed: a full UUID in a breadcrumb is
 * forty characters of noise that pushes the useful labels off a phone screen.
 * This is only the fallback: the page that fetched the record names it (see
 * `crumb-names.tsx`).
 */
function humanizeSegment(segment: string): string {
  if (UUID_PATTERN.test(segment)) return `#${segment.slice(0, 8)}`;
  return segment.replace(/[-_]/g, ' ').replace(/\b\w/g, (character) => character.toUpperCase());
}

/**
 * Build the trail for a pathname.
 *
 * Derived from the URL rather than passed down by each page, so a new route is
 * navigable the moment it exists and no page can forget to declare where it is.
 * `names` carries what the current page called the ids in its address.
 */
export function buildBreadcrumbs(
  pathname: string,
  names: ReadonlyMap<string, string> = new Map(),
): Crumb[] {
  const segments = pathname.split('/').filter(Boolean);

  return segments.map((segment, index) => {
    const path = `/${segments.slice(0, index + 1).join('/')}`;
    const known = PATH_LABELS[path] ?? SEGMENT_LABELS[segment];
    const current = index === segments.length - 1;

    return {
      label: known?.label ?? names.get(segment) ?? humanizeSegment(segment),
      href: current || known?.linkable === false ? null : path,
      current,
    };
  });
}
