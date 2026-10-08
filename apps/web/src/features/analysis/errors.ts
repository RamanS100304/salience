import { ApiError } from '@/lib/api/problem';

/**
 * What to tell a person when analysing a turn fails.
 *
 * Every failure the analyse endpoint can return, in the words of what happened
 * and what to do — not the HTTP status. The table is one place so the inspector,
 * the timeline row and the toast cannot describe the same failure three ways.
 *
 * `refreshAttempt` marks the failures that leave a row on the server which the
 * transcript has not seen: a `FAILED` attempt after a provider error, a `PENDING`
 * one someone else started, an abandoned one just cleared, or an attempt that
 * may have finished while the response was lost. In each, the interface fetches
 * the turn's latest prediction and patches it in, so what the row shows is what
 * is recorded rather than what the browser last heard.
 */

export type AnalyseFailureKind =
  | 'provider'
  | 'unavailable'
  | 'in_progress'
  | 'abandoned'
  | 'timeout'
  | 'forbidden'
  | 'not_found'
  | 'not_analysable'
  | 'other';

export interface AnalyseFailure {
  readonly kind: AnalyseFailureKind;
  readonly title: string;
  readonly detail: string;
  /** Whether asking again is a sensible thing to offer. */
  readonly retryable: boolean;
  readonly refreshAttempt: boolean;
  /** The server's code, for the request-id line. */
  readonly code: string | null;
}

export function describeAnalyseFailure(error: unknown): AnalyseFailure {
  if (!(error instanceof ApiError)) {
    return {
      kind: 'other',
      title: 'The analysis did not complete',
      detail: 'Something unexpected stopped it. Try again.',
      retryable: true,
      refreshAttempt: false,
      code: null,
    };
  }

  const base = { code: error.code };

  switch (error.code) {
    case 'AI_PROVIDER_ERROR':
      return {
        ...base,
        kind: 'provider',
        title: 'The model could not analyse this message',
        detail:
          'The model failed on this message. The failed attempt is on record, and trying again starts a new one.',
        retryable: true,
        refreshAttempt: true,
      };
    case 'AI_PROVIDER_UNAVAILABLE':
      return {
        ...base,
        kind: 'unavailable',
        title: 'The analysis service is unavailable',
        detail: 'Nothing was run. Try again in a moment.',
        retryable: true,
        refreshAttempt: false,
      };
    case 'ANALYSIS_IN_PROGRESS':
      return {
        ...base,
        kind: 'in_progress',
        title: 'This message is already being analysed',
        detail: 'Another request started it first. The result will appear here when it finishes.',
        retryable: false,
        refreshAttempt: true,
      };
    case 'ANALYSIS_ABANDONED':
      return {
        ...base,
        kind: 'abandoned',
        title: 'An earlier attempt stalled',
        detail: 'It had been running for more than five minutes and has been cleared. Try again.',
        retryable: true,
        refreshAttempt: true,
      };
    case 'MESSAGE_NOT_ANALYSABLE':
      return {
        ...base,
        kind: 'not_analysable',
        title: 'Only the person’s messages are analysed',
        detail: 'A counsellor’s or system message is recorded for context and never analysed.',
        retryable: false,
        refreshAttempt: false,
      };
    default:
      break;
  }

  if (error.code === 'API_TIMEOUT' || error.status === 504 || error.status === 0) {
    return {
      ...base,
      kind: 'timeout',
      title: 'The analysis is taking longer than expected',
      detail:
        'It may still finish on the server. The latest state of the message is being checked; try again if it does not appear.',
      retryable: true,
      refreshAttempt: true,
    };
  }
  if (error.isForbidden) {
    return {
      ...base,
      kind: 'forbidden',
      title: 'You can’t analyse this message',
      detail: 'Your role can read this conversation but not run analyses on it.',
      retryable: false,
      refreshAttempt: false,
    };
  }
  if (error.isNotFound) {
    return {
      ...base,
      kind: 'not_found',
      title: 'This message no longer exists',
      detail: 'It may have been deleted. Reload the conversation.',
      retryable: false,
      refreshAttempt: false,
    };
  }

  return {
    ...base,
    kind: 'other',
    title: 'The analysis did not complete',
    detail: error.detailOrMessage,
    retryable: error.isRetryable,
    refreshAttempt: false,
  };
}
