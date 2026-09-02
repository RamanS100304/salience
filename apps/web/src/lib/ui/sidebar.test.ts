import { describe, expect, it } from 'vitest';

import { parseSidebarCookie, serializeSidebarState } from './sidebar';

describe('sidebar preference', () => {
  it('treats only the explicit collapsed value as collapsed', () => {
    expect(parseSidebarCookie('collapsed')).toBe(true);
    expect(parseSidebarCookie('expanded')).toBe(false);
  });

  it('falls back to expanded for anything unrecognised', () => {
    // A missing, stale, or hand-edited cookie must not hide the navigation.
    expect(parseSidebarCookie(undefined)).toBe(false);
    expect(parseSidebarCookie(null)).toBe(false);
    expect(parseSidebarCookie('')).toBe(false);
    expect(parseSidebarCookie('true')).toBe(false);
  });

  it('round-trips', () => {
    expect(parseSidebarCookie(serializeSidebarState(true))).toBe(true);
    expect(parseSidebarCookie(serializeSidebarState(false))).toBe(false);
  });
});
