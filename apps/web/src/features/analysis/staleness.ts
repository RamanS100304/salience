import type { ActiveModels, Prediction, PredictionModels } from '@/types/api';

/**
 * Whether a stored analysis still describes what the platform would say today.
 *
 * A prediction is bound for good to the three model versions that made it
 * (ADR-009). When any of the three is replaced, that prediction is not wrong —
 * it is a record of what *that* model said — but a reader comparing two turns
 * analysed by different models is comparing unlike things, and should be told.
 * "Stale" is that signal, nothing more. It never hides or demotes the result.
 *
 * Compared by `name` and `version` only. The row id is not used because a model
 * can be re-registered under a new id with identical weights, and `provider` is
 * not used because switching a mock for a real provider always changes the name
 * as well; asking about either would flag turns the reader has no reason to
 * redo.
 */

export type ModelSlot = keyof PredictionModels;

/** The order the slots are shown in: the finding, then what drove it, then why. */
export const MODEL_SLOTS = [
  'distress',
  'emotion',
  'explainability',
] as const satisfies readonly ModelSlot[];

export const MODEL_SLOT_LABELS: Record<ModelSlot, string> = {
  distress: 'Distress classifier',
  emotion: 'Emotion classifier',
  explainability: 'Explainability',
};

export interface ModelIdentity {
  readonly name: string;
  readonly version: string;
}

export interface ModelDrift {
  readonly slot: ModelSlot;
  /** What produced the stored analysis. */
  readonly used: ModelIdentity;
  /** What would produce it today. */
  readonly running: ModelIdentity;
}

export function describeModel(model: ModelIdentity): string {
  return `${model.name} ${model.version}`;
}

/**
 * The slots whose model has changed since `models` made a prediction.
 *
 * Empty when `active` is `undefined`: while the running models are still being
 * fetched nothing is known to be stale, and flagging every turn for the second
 * it takes to find out would flash a warning across the whole timeline.
 */
export function modelDrift(
  models: PredictionModels,
  active: ActiveModels | undefined,
): readonly ModelDrift[] {
  if (!active) return [];

  return MODEL_SLOTS.flatMap((slot): ModelDrift[] => {
    const used = models[slot];
    const running = active[slot];
    return used.name === running.name && used.version === running.version
      ? []
      : [
          {
            slot,
            used: { name: used.name, version: used.version },
            running: { name: running.name, version: running.version },
          },
        ];
  });
}

/**
 * Whether the message was edited after this attempt began.
 *
 * The analysis reads the text when the attempt starts, so an edit at any later
 * moment means the stored result may describe words that are no longer there.
 * Measured against `created_at` of the prediction rather than its completion: an
 * edit made while the model was running is exactly the case that cannot be
 * resolved by looking at the result.
 *
 * `updated_at` moves only when the message row itself is written, and notes and
 * tags live in their own tables, so annotating a turn never trips this.
 */
export function textEditedSince(
  message: { readonly updated_at: string },
  prediction: Pick<Prediction, 'created_at'>,
): boolean {
  const edited = Date.parse(message.updated_at);
  const analysed = Date.parse(prediction.created_at);
  if (Number.isNaN(edited) || Number.isNaN(analysed)) return false;
  return edited > analysed;
}
