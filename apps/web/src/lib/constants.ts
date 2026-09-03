/** Product-level constants. Configurable values belong in `lib/env.ts`. */

export const APP_NAME = 'Salience';

export const APP_TAGLINE = 'Explainable AI conversation analytics';

export const APP_DESCRIPTION =
  'A decision-support platform that analyses conversational text for distress and ' +
  'emotion signals, and explains every prediction word by word.';

/**
 * The disclaimer required on every analysis surface and every export.
 * Kept identical to `DECISION_SUPPORT_DISCLAIMER` in the API.
 */
export const DECISION_SUPPORT_DISCLAIMER =
  'Salience is a decision-support and research tool. Its output is not a diagnosis ' +
  'and must not be used as a substitute for professional clinical judgement.';

export const REQUEST_ID_HEADER = 'X-Request-ID';
