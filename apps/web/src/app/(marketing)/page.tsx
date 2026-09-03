import type { ReadinessResponse, Vocabulary } from '@salience/contracts';
import { Activity, ArrowRight, BrainCircuit, ShieldCheck, Sparkles } from 'lucide-react';
import Link from 'next/link';

import { FadeIn } from '@/components/motion/fade-in';
import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { EmotionPalette, RiskPalette } from '@/components/shared/palette-grid';
import { StatusPill, type SystemStatus } from '@/components/shared/status-pill';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import { hasSession } from '@/lib/auth/session';
import { APP_NAME, APP_TAGLINE } from '@/lib/constants';

/**
 * The public landing page.
 *
 * It is deliberately more than a static splash: it renders live data fetched
 * from FastAPI on the server, which makes it a genuine end-to-end proof that
 * the Next.js server, the API, and the shared contract all agree. If the palette
 * below renders eight swatches, the whole M0 seam is working.
 *
 * It is also the only public door into the application, so it must offer the
 * way in. A delivered module nobody can navigate to has not been delivered.
 */

// The readiness probe must reflect the current state of the system, so this
// page is rendered per request rather than at build time.
export const dynamic = 'force-dynamic';

interface SystemState {
  readiness: ReadinessResponse | null;
  vocabulary: Vocabulary | null;
  error: string | null;
}

async function loadSystemState(): Promise<SystemState> {
  try {
    // 503 is an expected answer here, not a failure: it carries the full list of
    // failing checks, which is exactly what this page exists to show.
    const [readiness, vocabulary] = await Promise.all([
      serverFetch<ReadinessResponse>(endpoints.readiness(), { acceptStatuses: [503] }),
      serverFetch<Vocabulary>(endpoints.vocabulary()),
    ]);
    return { readiness, vocabulary, error: null };
  } catch (caught) {
    const message =
      caught instanceof ApiError
        ? caught.detailOrMessage
        : 'The API could not be reached. Start it with: uvicorn app.main:app --reload';
    return { readiness: null, vocabulary: null, error: message };
  }
}

export default async function LandingPage() {
  const { readiness, vocabulary, error } = await loadSystemState();
  const status: SystemStatus = readiness?.status ?? 'failed';

  // Cookie presence only — this page never decodes a token, and an expired
  // session simply lands on /login. Enough to avoid offering "Sign in" to
  // someone who is already signed in.
  const signedIn = await hasSession();

  return (
    <main className="relative min-h-dvh overflow-hidden">
      {/* Ambient background. Two soft radial washes rather than a busy pattern —
          the content is the interface, the background is not. */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(60rem_40rem_at_50%_-10%,hsl(var(--primary)/0.14),transparent),radial-gradient(40rem_30rem_at_90%_10%,hsl(var(--emotion-despair)/0.08),transparent)]"
      />

      <div className="container relative mx-auto max-w-5xl px-6 py-20 sm:py-28">
        <FadeIn>
          <header className="space-y-6">
            <Badge variant="outline" className="gap-2">
              <Sparkles className="size-3" aria-hidden />
              Module 3 — Conversation manager
            </Badge>

            <h1 className="text-gradient max-w-3xl text-balance text-4xl font-semibold tracking-tight sm:text-6xl">
              {APP_NAME}
            </h1>

            <p className="text-muted-foreground max-w-2xl text-pretty text-lg leading-relaxed">
              {APP_TAGLINE}. Salience analyses conversational text for distress and emotion signals
              — and shows you which words drove every prediction.
            </p>

            <div className="flex flex-wrap items-center gap-3">
              {signedIn ? (
                <Button asChild size="lg">
                  <Link href="/dashboard">
                    Open {APP_NAME}
                    <ArrowRight aria-hidden />
                  </Link>
                </Button>
              ) : (
                <>
                  <Button asChild size="lg">
                    <Link href="/login">
                      Sign in
                      <ArrowRight aria-hidden />
                    </Link>
                  </Button>
                  <Button asChild size="lg" variant="outline">
                    <Link href="/signup">Create an account</Link>
                  </Button>
                </>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <StatusPill status={status} label={`API ${status === 'ok' ? 'ready' : status}`} />
              <StatusPill
                status={vocabulary ? 'ok' : 'failed'}
                label={
                  vocabulary
                    ? `${vocabulary.emotions?.length ?? 0} emotion labels loaded`
                    : 'Contract unavailable'
                }
              />
            </div>
          </header>
        </FadeIn>

        <FadeIn delay={0.08}>
          <section className="mt-14 grid gap-4 sm:grid-cols-3">
            <Card>
              <CardHeader className="space-y-3">
                <BrainCircuit className="text-primary size-5" aria-hidden />
                <CardTitle className="text-base">Swappable models</CardTitle>
                <CardDescription>
                  Three protocol interfaces isolate every model behind one contract. Replacing the
                  mock providers with fine-tuned MentalBERT is a configuration change.
                </CardDescription>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="space-y-3">
                <Activity className="text-primary size-5" aria-hidden />
                <CardTitle className="text-base">Explainable by design</CardTitle>
                <CardDescription>
                  Every prediction carries per-word attribution weights, and every result is
                  attributed to a named, versioned model.
                </CardDescription>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="space-y-3">
                <ShieldCheck className="text-primary size-5" aria-hidden />
                <CardTitle className="text-base">Pseudonymous by schema</CardTitle>
                <CardDescription>
                  Subjects have no name, email, or contact field anywhere in the database. The
                  privacy surface is removed rather than managed.
                </CardDescription>
              </CardHeader>
            </Card>
          </section>
        </FadeIn>

        <FadeIn delay={0.16}>
          <section className="mt-14 space-y-8">
            <div className="space-y-2">
              <h2 className="text-xl font-semibold tracking-tight">Prediction vocabulary</h2>
              <p className="text-muted-foreground max-w-2xl text-sm leading-relaxed">
                Frozen at the architecture stage and served by the API, so the eight emotion labels
                below are the same ones the fine-tuned model will be trained against. The swatches
                are rendered from the design tokens the charts use.
              </p>
            </div>

            {vocabulary ? (
              <div className="space-y-8">
                <div className="space-y-3">
                  <h3 className="text-muted-foreground text-xs font-medium uppercase tracking-wider">
                    Emotion labels
                  </h3>
                  <EmotionPalette emotions={vocabulary.emotions} />
                </div>
                <div className="space-y-3">
                  <h3 className="text-muted-foreground text-xs font-medium uppercase tracking-wider">
                    Risk levels
                  </h3>
                  <RiskPalette levels={vocabulary.risk_levels} />
                </div>
              </div>
            ) : (
              <Card className="border-dashed">
                <CardContent className="p-6">
                  <p className="text-sm font-medium">Waiting for the API</p>
                  <p className="text-muted-foreground mt-1 text-sm">
                    {error ?? 'The vocabulary endpoint returned no data.'}
                  </p>
                </CardContent>
              </Card>
            )}
          </section>
        </FadeIn>

        {readiness ? (
          <FadeIn delay={0.24}>
            <section className="mt-14 space-y-4">
              <h2 className="text-xl font-semibold tracking-tight">System checks</h2>
              <div className="border-border overflow-hidden rounded-xl border">
                {readiness.checks.map((check, index) => (
                  <div
                    key={check.name}
                    className={`flex items-center justify-between gap-4 px-4 py-3 ${
                      index > 0 ? 'border-border border-t' : ''
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium capitalize">{check.name}</p>
                      <p className="text-muted-foreground truncate text-xs">
                        {check.detail ?? '—'}
                      </p>
                    </div>
                    <StatusPill status={check.status} />
                  </div>
                ))}
              </div>
            </section>
          </FadeIn>
        ) : null}

        <FadeIn delay={0.32}>
          <footer className="mt-16 space-y-6">
            <DisclaimerBanner />
            <p className="text-muted-foreground text-xs">
              Next: Module 4 — the AI service layer: deterministic mock providers behind the three
              interfaces MentalBERT will replace.
            </p>
          </footer>
        </FadeIn>
      </div>
    </main>
  );
}
