import type { CurrentUser, SessionSummary } from '@salience/contracts';
import { KeyRound, Laptop, ShieldCheck, UserRound } from 'lucide-react';
import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { FadeIn } from '@/components/motion/fade-in';
import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Separator } from '@/components/ui/separator';
import { logoutAction, revokeSessionAction } from '@/features/auth/actions';
import { RoleGate } from '@/features/auth/components/role-gate';
import { getCurrentUser } from '@/features/auth/queries';
import { readReaderTimeZone } from '@/lib/reader-time-zone';
import { endpoints } from '@/lib/api/endpoints';
import { ApiError } from '@/lib/api/problem';
import { serverFetch } from '@/lib/api/server';
import { formatDateTime, formatRelative, formatUserAgent } from '@/lib/format';

export const metadata: Metadata = { title: 'Account' };

// Sessions change from under the page, so it is rendered per request.
export const dynamic = 'force-dynamic';

const ROLE_DESCRIPTION: Record<string, string> = {
  ADMIN: 'Full access, including user management and the audit trail.',
  RESEARCHER: 'Create and analyse conversations you own.',
  REVIEWER: 'Read assigned conversations, annotate, and generate reports.',
};

async function loadAccount(): Promise<{ user: CurrentUser; sessions: SessionSummary[] }> {
  try {
    // `getCurrentUser` is request-cached, so this shares the single
    // `/auth/me` call the application shell has already made this render.
    const [user, sessions] = await Promise.all([
      getCurrentUser(),
      serverFetch<SessionSummary[]>(endpoints.auth.sessions()),
    ]);
    return { user, sessions };
  } catch (error) {
    // Middleware has already tried to renew. A 401 here means the session is
    // genuinely gone — the family was revoked, or reuse was detected.
    if (error instanceof ApiError && (error.isUnauthorized || error.isForbidden)) {
      redirect('/login');
    }
    throw error;
  }
}

export default async function AccountPage() {
  const { user, sessions } = await loadAccount();
  const timeZone = await readReaderTimeZone(user);

  return (
    <div className="space-y-10">
      <FadeIn>
        <PageHeader
          title="Account"
          description="Your identity, what your role permits, and where you are signed in."
        />
      </FadeIn>

      <FadeIn delay={0.06}>
        <section className="grid gap-4 sm:grid-cols-3">
          <Card>
            <CardHeader className="space-y-3">
              <UserRound className="text-primary size-5" aria-hidden />
              <CardTitle className="text-base">{user.full_name}</CardTitle>
              <CardDescription className="break-all">{user.email}</CardDescription>
            </CardHeader>
          </Card>

          <Card>
            <CardHeader className="space-y-3">
              <ShieldCheck className="text-primary size-5" aria-hidden />
              <CardTitle className="flex items-center gap-2 text-base">
                Role
                <Badge>{user.role}</Badge>
              </CardTitle>
              <CardDescription>{ROLE_DESCRIPTION[user.role] ?? 'Custom role.'}</CardDescription>
            </CardHeader>
          </Card>

          <Card>
            <CardHeader className="space-y-3">
              <KeyRound className="text-primary size-5" aria-hidden />
              <CardTitle className="text-base">Last sign-in</CardTitle>
              <CardDescription>
                {user.last_login_at
                  ? formatDateTime(user.last_login_at, timeZone)
                  : 'This is your first.'}
              </CardDescription>
            </CardHeader>
          </Card>
        </section>
      </FadeIn>

      <FadeIn delay={0.12}>
        <section className="space-y-4">
          <div className="space-y-1">
            <h2 className="text-lg font-semibold tracking-tight">Permissions</h2>
            <p className="text-muted-foreground text-sm">
              Resolved on the server from your role and sent with your profile, so the interface and
              the API can never disagree about what you may do.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {user.permissions.map((permission) => (
              <Badge key={permission} variant="outline" className="font-mono text-[11px]">
                {permission}
              </Badge>
            ))}
          </div>

          <RoleGate
            permissions={user.permissions}
            role={user.role}
            permission="user:manage"
            fallback={
              <p className="text-muted-foreground text-xs">
                Administration tools are hidden because your role does not include{' '}
                <code className="font-mono">user:manage</code>. The API enforces the same rule
                independently.
              </p>
            }
          >
            <Card className="border-primary/30 bg-primary/5">
              <CardHeader className="space-y-1">
                <CardTitle className="text-sm">Administration</CardTitle>
                <CardDescription>
                  You can list and manage accounts. Full management arrives in Module 9.
                </CardDescription>
              </CardHeader>
            </Card>
          </RoleGate>
        </section>
      </FadeIn>

      <FadeIn delay={0.18}>
        <section className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="space-y-1">
              <h2 className="text-lg font-semibold tracking-tight">Active sessions</h2>
              <p className="text-muted-foreground text-sm">
                One entry per signed-in device. Anything you do not recognise should be revoked.
              </p>
            </div>

            <form action={logoutAction}>
              <input type="hidden" name="all_sessions" value="on" />
              <Button type="submit" variant="outline" size="sm">
                Sign out everywhere
              </Button>
            </form>
          </div>

          <Card className="overflow-hidden">
            <CardContent className="p-0">
              {sessions.length === 0 ? (
                <p className="text-muted-foreground p-6 text-sm">No active sessions.</p>
              ) : (
                sessions.map((session, index) => (
                  <div key={session.id}>
                    {index > 0 ? <Separator /> : null}
                    <div className="flex flex-wrap items-center justify-between gap-4 p-4">
                      <div className="flex min-w-0 items-start gap-3">
                        <Laptop
                          className="text-muted-foreground mt-0.5 size-4 shrink-0"
                          aria-hidden
                        />
                        <div className="min-w-0 space-y-1">
                          <p className="flex items-center gap-2 text-sm font-medium">
                            {formatUserAgent(session.user_agent)}
                            {session.is_current ? (
                              <Badge variant="success">This device</Badge>
                            ) : null}
                          </p>
                          <p className="text-muted-foreground text-xs">
                            {session.ip_address ?? 'Unknown address'} · signed in{' '}
                            {formatRelative(session.created_at)} · last used{' '}
                            {formatRelative(session.last_used_at)}
                          </p>
                        </div>
                      </div>

                      {session.is_current ? (
                        <span className="text-muted-foreground text-xs">
                          Expires {formatRelative(session.expires_at)}
                        </span>
                      ) : (
                        <form action={revokeSessionAction}>
                          <input type="hidden" name="session_id" value={session.id} />
                          <Button type="submit" variant="ghost" size="sm">
                            Revoke
                          </Button>
                        </form>
                      )}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <p className="text-muted-foreground text-xs leading-relaxed">
            Revoking ends the whole rotation chain for that device, not just its newest token.
            Salience also revokes a chain automatically if a token is ever replayed, which turns a
            stolen session into a single use followed by a forced sign-out.
          </p>
        </section>
      </FadeIn>
    </div>
  );
}
