import type { AnalysisResult } from '@/types/api';

/**
 * When a finding is shown as uncertain (M6 review).
 *
 * A clinician is not shown confidence percentages: a number like "62%" invites
 * a precision the model does not have, and asks the reader to decide what it
 * means. Instead a finding the model was unsure of is marked "Uncertain — read
 * carefully", and every other finding is shown plainly. The percentages stay
 * available to the people who run the models, under "Technical details".
 *
 * **Risk** is uncertain below the reader's own high-risk threshold (ADR-056) —
 * the same line the analytics use to decide whether a High rating counts as
 * high risk. So a message the transcript marks uncertain is exactly a message
 * the figures leave out, and the two never disagree.
 *
 * **Emotion** is one of eight labels, so its confidence runs lower than a
 * three-level risk rating and the risk threshold would mark nearly every
 * emotion uncertain. It is uncertain below one half: when the model put more
 * weight on the other seven together than on the one it named.
 */

/** The API's default threshold, for a reader with no settings row (`user_settings.py`). */
export const DEFAULT_HIGH_RISK_THRESHOLD = 0.7;

/** Below this, the named emotion was less likely than "something else". */
export const EMOTION_UNCERTAIN_BELOW = 0.5;

export interface Certainty {
  readonly riskUncertain: boolean;
  readonly emotionUncertain: boolean;
}

export function certainty(
  result: Pick<AnalysisResult, 'risk_confidence' | 'emotion_confidence'>,
  riskThreshold: number,
): Certainty {
  return {
    riskUncertain: result.risk_confidence < riskThreshold,
    emotionUncertain: result.emotion_confidence < EMOTION_UNCERTAIN_BELOW,
  };
}
