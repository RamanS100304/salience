'use client';

import { toast } from 'sonner';

/**
 * The product's notification vocabulary.
 *
 * A thin, deliberate surface over sonner rather than calling it directly from
 * features. Two reasons: every toast in the product then reads the same way,
 * and the toast library becomes replaceable by editing one file.
 *
 * Toasts announce the *outcome of an action the user took*. They are not an
 * error-reporting channel: a page that failed to load renders `<ErrorState>`,
 * because a notification that disappears after four seconds is not where you
 * put information someone needs in order to recover.
 */
export const notify = {
  success(message: string, description?: string) {
    return toast.success(message, { description });
  },

  error(message: string, description?: string) {
    return toast.error(message, { description });
  },

  info(message: string, description?: string) {
    return toast(message, { description });
  },

  /**
   * Bind a toast to a promise's lifecycle.
   *
   * Used for actions long enough to need feedback but short enough not to
   * deserve a loading screen — the analysis and report actions in later modules.
   */
  promise<T>(
    promise: Promise<T>,
    messages: { loading: string; success: string; error: string },
  ): void {
    void toast.promise(promise, messages);
  },
};
