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

export const LazyRiskColumnsPlot = dynamic(
  () => import('./risk-columns-plot').then((m) => m.RiskColumnsPlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);

export const LazyHighRiskSharePlot = dynamic(
  () => import('./high-risk-share-plot').then((m) => m.HighRiskSharePlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);

export const LazyEmotionColumnsPlot = dynamic(
  () => import('./emotion-columns-plot').then((m) => m.EmotionColumnsPlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);

export const LazyRiskByMessagePlot = dynamic(
  () => import('./risk-by-message-plot').then((m) => m.RiskByMessagePlot),
  { ssr: false, loading: placeholder(PLOT_HEIGHT.line) },
);
