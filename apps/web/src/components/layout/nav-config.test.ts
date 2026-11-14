import { describe, expect, it } from 'vitest';

import type { Permission } from '@salience/contracts';

import { buildBreadcrumbs, isActivePath, visibleItems, visibleSections } from './nav-config';

// The three role permission sets, mirroring `app/core/permissions.py`.
const REVIEWER: Permission[] = [
  'person:read_own',
  'note:write',
  'tag:write',
  'report:generate',
  'model:read',
];
const ADMIN: Permission[] = [...REVIEWER, 'user:manage', 'audit:read', 'person:read_all'];

describe('visibleSections', () => {
  it('hides items whose permission the user does not hold', () => {
    const labels = visibleItems(REVIEWER).map((item) => item.label);
    expect(labels).toContain('People');
    expect(labels).not.toContain('Users');
    expect(labels).not.toContain('Audit log');
  });

  it('shows administration items to an admin', () => {
    const labels = visibleItems(ADMIN).map((item) => item.label);
    expect(labels).toContain('Audit log');
  });

  it('offers no Users page to anyone: user administration is not built', () => {
    // Removed from the sidebar, the drawer and the palette alike, since they are
    // three renderings of this one list; the address shows Page not found.
    for (const permissions of [REVIEWER, ADMIN]) {
      expect(visibleItems(permissions).map((item) => item.href)).not.toContain('/settings/users');
    }
  });

  it('lists nothing as still to come', () => {
    expect(visibleItems(ADMIN).filter((item) => item.status === 'planned')).toEqual([]);
  });

  it('drops a section that has become empty', () => {
    // A section heading over nothing advertises what the user cannot reach.
    const sections = visibleSections(['report:generate']).map((section) => section.id);
    expect(sections).toContain('workspace');
    expect(sections).not.toContain('governance');
  });

  it('always shows items that require no permission', () => {
    expect(visibleItems([]).map((item) => item.label)).toContain('Dashboard');
  });
});

describe('isActivePath', () => {
  it('matches the route and everything nested under it', () => {
    expect(isActivePath('/persons', '/persons')).toBe(true);
    expect(isActivePath('/persons/018f/sessions/01a2', '/persons')).toBe(true);
  });

  it('does not match a different route that shares a prefix', () => {
    expect(isActivePath('/reports-archive', '/reports')).toBe(false);
    expect(isActivePath('/dashboard', '/persons')).toBe(false);
  });
});

describe('buildBreadcrumbs', () => {
  it('labels known routes and marks the last one current', () => {
    expect(buildBreadcrumbs('/dashboard')).toEqual([
      { label: 'Dashboard', href: null, current: true },
    ]);
  });

  it('does not link a grouping segment that has no page', () => {
    const crumbs = buildBreadcrumbs('/settings/model');
    expect(crumbs[0]).toEqual({ label: 'Settings', href: null, current: false });
    expect(crumbs[1]).toEqual({ label: 'Model information', href: null, current: true });
  });

  it('links every ancestor that is a real route', () => {
    const crumbs = buildBreadcrumbs('/persons/0192f8c1-1111-7000-8000-000000000000');
    expect(crumbs[0]).toEqual({ label: 'People', href: '/persons', current: false });
    // A full UUID would push the useful labels off a phone screen.
    expect(crumbs[1]?.label).toBe('#0192f8c1');
    expect(crumbs[1]?.current).toBe(true);
  });

  it('shows the name a page registered for an id, and the short id without one', () => {
    const person = '01a116bd-1111-7000-8000-000000000000';
    const session = '01a116bd-2222-7000-8000-000000000000';
    const path = `/persons/${person}/sessions/${session}/analytics`;
    const named = buildBreadcrumbs(
      path,
      new Map([
        [person, 'Demo B'],
        [session, 'Escalation'],
      ]),
    );
    expect(named.map((c) => c.label)).toEqual([
      'People',
      'Demo B',
      'Conversations',
      'Escalation',
      'Analytics',
    ]);
    expect(named[1]?.href).toBe(`/persons/${person}`);
    // UUIDv7 ids share their time prefix: unnamed, both read the same.
    expect(buildBreadcrumbs(path).map((c) => c.label)).toEqual([
      'People',
      '#01a116bd',
      'Conversations',
      '#01a116bd',
      'Analytics',
    ]);
  });

  it('humanises an unregistered segment rather than printing the slug', () => {
    expect(buildBreadcrumbs('/persons/new-subject')[1]?.label).toBe('New Subject');
  });

  it('names the conversation grouping segment and does not link it', () => {
    // `/persons/<id>/sessions` is a real URL segment with no page behind it,
    // and no exact-path entry can register it because the id varies.
    const crumbs = buildBreadcrumbs(
      '/persons/018f1e5a-0000-7000-8000-000000000001/sessions/018f1e5a-0000-7000-8000-000000000002',
    );

    expect(crumbs.map((crumb) => crumb.label)).toEqual([
      'People',
      '#018f1e5a',
      'Conversations',
      '#018f1e5a',
    ]);
    expect(crumbs[2]?.href).toBeNull();
    expect(crumbs[1]?.href).toBe('/persons/018f1e5a-0000-7000-8000-000000000001');
    expect(crumbs.at(-1)?.current).toBe(true);
  });

  it('returns nothing at the root', () => {
    expect(buildBreadcrumbs('/')).toEqual([]);
  });
});
