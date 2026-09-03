import { describe, expect, it, vi } from 'vitest';

import { eager } from './eager';

describe('eager', () => {
  it('starts the work immediately rather than on first await', async () => {
    const started = vi.fn();
    const value = eager(
      (async () => {
        started();
        return 'done';
      })(),
    );

    // The function body has already run, before anything awaited the result.
    expect(started).toHaveBeenCalledTimes(1);
    await expect(value()).resolves.toBe('done');
  });

  it('rethrows the original rejection when it is asked for', async () => {
    const failure = new Error('nope');
    const value = eager(Promise.reject(failure));

    await expect(value()).rejects.toBe(failure);
  });

  it('never leaves a rejection unhandled when the caller walks away', async () => {
    // This is the whole reason the helper exists. A bare `Promise.reject` that
    // nobody awaits raises an unhandled rejection; wrapped, it does not, so a
    // guard may refuse and abandon an in-flight fetch safely.
    const unhandled = vi.fn();
    process.on('unhandledRejection', unhandled);

    eager(Promise.reject(new Error('abandoned')));
    await new Promise((resolve) => setTimeout(resolve, 20));

    process.off('unhandledRejection', unhandled);
    expect(unhandled).not.toHaveBeenCalled();
  });

  it('returns the same value however many times it is read', async () => {
    const value = eager(Promise.resolve(42));

    await expect(value()).resolves.toBe(42);
    await expect(value()).resolves.toBe(42);
  });
});
