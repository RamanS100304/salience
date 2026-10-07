'use client';

import dynamic from 'next/dynamic';

import { PLOT_HEIGHT } from '@/components/charts/theme';
import { Skeleton } from '@/components/ui/skeleton';

/**
 * The Recharts plots, loaded after the page.
 *
 * Recharts and its d3 dependencies are the largest thing M6 adds, and nothing
 * about a page's first paint needs them: the card, its title, its legend, its
 * summary and its table are all rendered with the page, and only the drawing
 * waits for this chunk. It also keeps Recharts out of every route that does not
 * draw a chart — the conversation workspace above all (START-HERE §0: 249 kB).
 *
 * `ssr: false` because a responsive chart measures its container, which a
 * server cannot; the placeholder holds the plot's exact height meanwhile, so
 * nothing moves when it arrives.
 */

function placeholder(height: number) {
  function PlotPlaceholder() {
    return <Skeleton className="w-full rounded-lg" style={{ height }} />;
  }
  return PlotPlaceholder;
}

export const LazyRiskTrendPlot = dynamic(
  () => import('./risk-trend-plot').then((m) => m.RiskTrendPlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);

export const LazyConfidencePlot = dynamic(
  () => import('./confidence-plot').then((m) => m.ConfidencePlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);

export const LazyEmotionDonutPlot = dynamic(
  () => import('./emotion-donut-plot').then((m) => m.EmotionDonutPlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.donut) },
);

export const LazyRiskByTurnPlot = dynamic(
  () => import('./risk-by-turn-plot').then((m) => m.RiskByTurnPlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);

export const LazyRiskColumnsPlot = dynamic(
  () => import('./risk-columns-plot').then((m) => m.RiskColumnsPlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);
