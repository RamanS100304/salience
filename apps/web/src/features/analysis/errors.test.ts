import { describe, expect, it } from 'vitest';

import { ApiError } from '@/lib/api/problem';

import { describeAnalyseFailure } from './errors';

const failure = (status: number, code: string) =>
  describeAnalyseFailure(new ApiError('x', { status, code }));

describe('describeAnalyseFailure', () => {
  it('offers a retry after a provider error, and refreshes the recorded attempt', () => {
    expect(failure(502, 'AI_PROVIDER_ERROR')).toMatchObject({
      kind: 'provider',
      retryable: true,
      refreshAttempt: true,
    });
  });

  it('offers a retry when the service is unavailable, with nothing to refresh', () => {
    expect(failure(503, 'AI_PROVIDER_UNAVAILABLE')).toMatchObject({
      kind: 'unavailable',
      retryable: true,
      refreshAttempt: false,
    });
  });

  it('does not offer a retry while someone else is analysing the turn', () => {
    expect(failure(409, 'ANALYSIS_IN_PROGRESS')).toMatchObject({
      kind: 'in_progress',
      retryable: false,
      refreshAttempt: true,
    });
  });

  it('offers a retry after an abandoned attempt is cleared', () => {
    expect(failure(409, 'ANALYSIS_ABANDONED')).toMatchObject({
      kind: 'abandoned',
      retryable: true,
      refreshAttempt: true,
    });
  });

  it('treats a client timeout as possibly finished', () => {
    expect(failure(0, 'API_TIMEOUT')).toMatchObject({ kind: 'timeout', refreshAttempt: true });
    expect(failure(504, 'API_TIMEOUT').kind).toBe('timeout');
  });

  it('explains a refusal without offering a retry', () => {
    expect(failure(403, 'PERMISSION_DENIED')).toMatchObject({
      kind: 'forbidden',
      retryable: false,
    });
    expect(failure(404, 'MESSAGE_NOT_FOUND')).toMatchObject({
      kind: 'not_found',
      retryable: false,
    });
    expect(failure(422, 'MESSAGE_NOT_ANALYSABLE')).toMatchObject({
      kind: 'not_analysable',
      retryable: false,
    });
  });

  it('copes with something that is not an ApiError', () => {
    expect(describeAnalyseFailure(new Error('boom'))).toMatchObject({
      kind: 'other',
      retryable: true,
    });
  });

  it('falls back to the server’s own wording for an unknown code', () => {
    const result = describeAnalyseFailure(
      new ApiError('fallback', {
        status: 500,
        code: 'SOMETHING_NEW',
        problem: { detail: 'The server explains.' } as never,
      }),
    );
    expect(result).toMatchObject({
      kind: 'other',
      detail: 'The server explains.',
      retryable: true,
    });
  });
});
