import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renewSession } from './renew';

/**
 * Only a refusal may sign the user out (ADR-084). A renewal the API could not
 * answer, because it was down, timed out or failed, keeps the session.
 */
describe('renewSession', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubEnv('API_INTERNAL_URL', 'http://127.0.0.1:8000');
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    fetchMock.mockReset();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  const pair = { access_token: 'a2', refresh_token: 'r2', token_type: 'bearer', expires_in: 900 };

  it('returns the new pair when the API renews', async () => {
    fetchMock.mockResolvedValueOnce(Response.json(pair));
    await expect(renewSession('r-ok')).resolves.toEqual({ outcome: 'renewed', tokens: pair });
  });

  it.each([401, 403, 422])('is refused when the API answers %i', async (status) => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status }));
    await expect(renewSession(`r-${status}`)).resolves.toEqual({ outcome: 'refused' });
  });

  it.each([500, 503, 504])(
    'is unavailable, not refused, when the API answers %i',
    async (status) => {
      fetchMock.mockResolvedValueOnce(new Response(null, { status }));
      await expect(renewSession(`r-${status}`)).resolves.toEqual({ outcome: 'unavailable' });
    },
  );

  it('is unavailable when the API cannot be reached or does not answer in time', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('fetch failed'));
    await expect(renewSession('r-down')).resolves.toEqual({ outcome: 'unavailable' });

    fetchMock.mockRejectedValueOnce(new DOMException('timed out', 'TimeoutError'));
    await expect(renewSession('r-slow')).resolves.toEqual({ outcome: 'unavailable' });
  });

  it('bounds the call like every other call to the API', async () => {
    fetchMock.mockResolvedValueOnce(Response.json(pair));
    await renewSession('r-signal');
    expect(fetchMock.mock.calls[0]?.[1]?.signal).toBeInstanceOf(AbortSignal);
  });

  it('still presents one token once when callers race', async () => {
    fetchMock.mockResolvedValueOnce(Response.json(pair));
    const [first, second] = await Promise.all([renewSession('r-race'), renewSession('r-race')]);
    expect(first).toBe(second);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
