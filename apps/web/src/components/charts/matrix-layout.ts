import { RISK_ORDER, RISK_TOKENS } from '@/lib/design/tokens';
import type { RiskLevel, RiskTransition } from '@/types/api';

import { type IntensityLevel, intensity } from './intensity';

/**
 * The risk transition matrix (architecture §9): how often one analysed turn's
 * risk was followed by the next one's, within a conversation.
 *
 * Rows are the earlier turn and columns the later one, both High → Low, the
 * order every risk legend uses. A step is "up" when the later turn's level is
 * higher, which is the movement §9 calls the strongest early-warning signal in
 * the dataset; a cell says so with an arrow as well as its position, so the
 * reading never depends on finding the diagonal.
 */

export type StepDirection = 'up' | 'down' | 'same';

export interface MatrixCell {
  from: RiskLevel;
  to: RiskLevel;
  count: number;
  /** Of the transitions out of `from`; null when there are none. */
  rowShare: number | null;
  level: IntensityLevel;
  direction: StepDirection;
}

export interface TransitionMatrix {
  rows: { from: RiskLevel; total: number; cells: MatrixCell[] }[];
  total: number;
  up: number;
  down: number;
  same: number;
  /** Steps into High from a lower level, by where they came from. */
  intoHigh: { from: RiskLevel; count: number }[];
}

function direction(from: RiskLevel, to: RiskLevel): StepDirection {
  const a = RISK_TOKENS[from].score;
  const b = RISK_TOKENS[to].score;
  if (b > a) return 'up';
  if (b < a) return 'down';
  return 'same';
}

export function buildMatrix(transitions: readonly RiskTransition[]): TransitionMatrix {
  const count = (from: RiskLevel, to: RiskLevel) =>
    transitions.find((t) => t.from_level === from && t.to_level === to)?.count ?? 0;
  const max = transitions.reduce((m, t) => Math.max(m, t.count), 0);

  const rows = RISK_ORDER.map((from) => {
    const counts = RISK_ORDER.map((to) => count(from, to));
    const total = counts.reduce((a, b) => a + b, 0);
    return {
      from,
      total,
      cells: RISK_ORDER.map((to, index) => {
        const n = counts[index] ?? 0;
        return {
          from,
          to,
          count: n,
          rowShare: total ? n / total : null,
          level: intensity(n, max),
          direction: direction(from, to),
        };
      }),
    };
  });

  const cells = rows.flatMap((row) => row.cells);
  const sum = (d: StepDirection) =>
    cells.filter((c) => c.direction === d).reduce((a, c) => a + c.count, 0);

  return {
    rows,
    total: cells.reduce((a, c) => a + c.count, 0),
    up: sum('up'),
    down: sum('down'),
    same: sum('same'),
    intoHigh: RISK_ORDER.filter((level) => level !== 'High').map((from) => ({
      from,
      count: count(from, 'High'),
    })),
  };
}
