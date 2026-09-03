import type { ProblemDetail } from '@salience/contracts';

/**
 * A failed API call, carrying the server's Problem Details document.
 *
 * Every non-2xx response the API can return is an RFC 9457 document, so error
 * handling in the UI never has to guess at a shape: `code` drives branching,
 * `detail` is safe to show a user, and `requestId` is what they quote in a bug
 * report.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly problem: ProblemDetail | null;
  readonly requestId: string | null;

  constructor(
    message: string,
    options: {
      status: number;
      code?: string;
      problem?: ProblemDetail | null;
      requestId?: string | null;
      cause?: unknown;
    },
  ) {
    super(message, { cause: options.cause });
    this.name = 'ApiError';
    this.status = options.status;
    this.code = options.code ?? 'UNKNOWN_ERROR';
    this.problem = options.problem ?? null;
    this.requestId = options.requestId ?? null;
  }

  /** The server's explanation when there is one, otherwise the thrown message. */
  get detailOrMessage(): string {
    return this.problem?.detail ?? this.message;
  }

  /** Field-level validation failures, empty for every other error class. */
  get fieldErrors(): Array<{ field: string; message: string }> {
    return (this.problem?.errors ?? []).map((error) => ({
      field: error.field,
      message: error.message,
    }));
  }

  get isUnauthorized(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  /** Whether retrying the identical request could plausibly succeed. */
  get isRetryable(): boolean {
    return this.status >= 500 || this.status === 429;
  }
}

/** Build an ApiError from a Response, parsing the Problem Details body. */
export async function apiErrorFromResponse(response: Response): Promise<ApiError> {
  let problem: ProblemDetail | null = null;
  try {
    const body: unknown = await response.json();
    if (body && typeof body === 'object' && 'code' in body && 'status' in body) {
      problem = body as ProblemDetail;
    }
  } catch {
    // A non-JSON error body (a proxy timeout page, say) is not exceptional here.
  }

  return new ApiError(problem?.detail ?? `Request failed with status ${response.status}`, {
    status: response.status,
    code: problem?.code,
    problem,
    requestId: problem?.request_id ?? response.headers.get('X-Request-ID'),
  });
}
