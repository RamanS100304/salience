import type { AuditEntry, AuditSubject } from '@/types/api';

/**
 * One audit entry as a sentence a clinician can read (ADR-082).
 *
 * The API sends facts — who, which action, what it was about and whether that
 * can still be opened — and this module words them. A sentence is a list of
 * segments: plain text, a name in bold, or a link to the record as it is now.
 * A deleted record is named and marked "(deleted)"; nothing that cannot be
 * opened is linked, and when a record can no longer be opened the sentence
 * ends by saying what was deleted since — the record itself, or the
 * conversation or person it belongs to — unless the entry is that deletion.
 *
 * Never written here: a note's text, a tag's name, a message's text, or the
 * address someone typed when a sign-in failed. The trail does not hold the
 * first three, and the fourth stays in the entry's Technical details.
 */

export type Segment =
  | { kind: 'text'; text: string }
  | { kind: 'name'; text: string }
  | { kind: 'link'; text: string; href: string };

const text = (value: string): Segment => ({ kind: 'text', text: value });
const name = (value: string): Segment => ({ kind: 'name', text: value });

/** Who made the entry, as the sentence and the "who" filter call them. */
export const NO_ACCOUNT_LABELS = {
  anonymous: 'Someone without an account',
  system: 'Salience',
} as const;

export function actorLabel(entry: Pick<AuditEntry, 'actor' | 'no_account'>): string {
  if (entry.actor) return entry.actor.full_name || entry.actor.email;
  return NO_ACCOUNT_LABELS[entry.no_account ?? 'system'];
}

// -------------------------------------------------------------- subjects --
function quoted(title: string | null | undefined): string {
  return title ? `“${title}”` : 'a conversation';
}

function linkOrName(label: string, href: string | null, exists: boolean | null): Segment[] {
  return exists && href ? [{ kind: 'link', text: label, href }] : [name(label)];
}

function conversationHref(subject: AuditSubject, turn?: number | null): string | null {
  if (!subject.person_id || !subject.session_id) return null;
  const path = `/persons/${subject.person_id}/sessions/${subject.session_id}`;
  return turn ? `${path}?turn=${turn}` : path;
}

function whose(subject: AuditSubject): Segment[] {
  return subject.person_code ? [text(' ('), name(subject.person_code), text(')')] : [];
}

/** "the person Demo A" */
function person(subject: AuditSubject): Segment[] {
  const label = subject.name ?? 'a person';
  const href = `/persons/${subject.id}`;
  return [text('the person '), ...linkOrName(label, href, subject.exists)];
}

/** "the conversation “Night call” (Demo A)" */
function conversation(subject: AuditSubject): Segment[] {
  return [
    text('the conversation '),
    ...linkOrName(quoted(subject.name), conversationHref(subject), subject.exists),
    ...whose(subject),
  ];
}

/** "message 4 in “Night call” (Demo A)" */
function message(subject: AuditSubject): Segment[] {
  const label = subject.sequence_no ? `message ${subject.sequence_no}` : 'a message';
  if (!subject.session_id || subject.sequence_no == null) return [name(label)];
  return [
    ...linkOrName(label, conversationHref(subject, subject.sequence_no), subject.exists),
    text(' in '),
    name(quoted(subject.session_title)),
    ...whose(subject),
  ];
}

/** "a report on “Night call” (Demo A)", "a report on Demo A", or an erased one. */
function report(subject: AuditSubject): Segment[] {
  if (!subject.exists) return [text('a report that has since been deleted')];
  const link: Segment = { kind: 'link', text: 'a report', href: '/reports?everyone=true' };
  if (subject.session_title) {
    return [link, text(' on '), name(quoted(subject.session_title)), ...whose(subject)];
  }
  return subject.person_code ? [link, text(' on '), name(subject.person_code)] : [link];
}

function subjectPhrase(subject: AuditSubject | null): Segment[] {
  if (!subject) return [];
  switch (subject.kind) {
    case 'person':
      return person(subject);
    case 'conversation':
      return conversation(subject);
    case 'message':
      return message(subject);
    case 'report':
      return report(subject);
    case 'account':
      return subject.name ? [name(subject.name)] : [text('an account')];
    case 'tag':
      return [text('a tag')];
    case 'sign_in':
      return [text('a signed-in device')];
  }
}

/** What became of the record since, unless the entry is that very deletion. */
const DELETED_SINCE: Record<'person' | 'conversation' | 'message', string> = {
  person: ' — the person has since been deleted',
  conversation: ' — the conversation has since been deleted',
  message: ' — the message has since been deleted',
};

const DELETES: Partial<Record<AuditEntry['action'], AuditSubject['kind']>> = {
  'person.delete': 'person',
  'session.delete': 'conversation',
  'message.delete': 'message',
};

function since(entry: AuditEntry): Segment[] {
  const subject = entry.subject;
  if (!subject || subject.exists !== false || subject.kind === 'report') return [];
  const deleted = subject.deleted;
  if (deleted === 'person' || deleted === 'conversation' || deleted === 'message') {
    return DELETES[entry.action] === deleted ? [] : [text(DELETED_SINCE[deleted])];
  }
  return [text(' — it can no longer be opened')];
}

// --------------------------------------------------------------- changes --
function count(changes: Record<string, unknown>, key: string): number | null {
  const value = changes[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function flag(changes: Record<string, unknown>, key: string): boolean {
  return changes[key] === true;
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

// ------------------------------------------------------------- sentences --
/**
 * The entry as a sentence. Who did it comes first, in bold, except where the
 * account named is the one someone tried to sign in as.
 */
export function describeEntry(entry: AuditEntry): Segment[] {
  return [...sentence(entry), ...since(entry)];
}

function sentence(entry: AuditEntry): Segment[] {
  const who = name(actorLabel(entry));
  const about = subjectPhrase(entry.subject);
  const changes = entry.changes;

  switch (entry.action) {
    // ----------------------------------------------- sign-in and accounts
    case 'auth.register':
      return [who, text(' created their account')];
    case 'auth.login':
      return [
        who,
        text(
          flag(changes, 'remember_me') ? ' signed in, and asked to stay signed in' : ' signed in',
        ),
      ];
    case 'auth.login_failed': {
      if (!entry.actor) {
        return [text('Someone tried to sign in with an email address that has no account')];
      }
      if (changes.reason === 'account_disabled') {
        return [
          text('Someone tried to sign in as '),
          who,
          text(', but the account is switched off'),
        ];
      }
      return [
        text('Someone tried to sign in as '),
        who,
        text(' with a wrong password'),
        ...(flag(changes, 'locked') ? [text('; the account is now locked for a while')] : []),
      ];
    }
    case 'auth.login_locked':
      return [
        text('Someone tried to sign in as '),
        who,
        text(' while the account was locked after too many wrong passwords'),
      ];
    case 'auth.logout':
      return [
        who,
        text(flag(changes, 'all_sessions') ? ' signed out on every device' : ' signed out'),
      ];
    case 'auth.token_refreshed':
      return [who, text('’s sign-in was renewed automatically')];
    case 'auth.token_reuse_detected':
      return [
        text('Salience signed '),
        who,
        text(
          ' out of a device, because an old sign-in key was used again (it may have been copied)',
        ),
      ];
    case 'auth.password_reset_requested':
      return [who, text(' asked for a password reset email')];
    case 'auth.password_reset_completed':
      return [who, text(' set a new password from a reset email')];
    case 'auth.password_changed':
      return [who, text(' changed their password')];
    case 'auth.session_revoked':
      return [who, text(' signed out one of their devices')];

    // ------------------------------------------------------------- people
    case 'person.create':
      return [who, text(' added '), ...about];
    case 'person.update':
      return [who, text(' edited the details of '), ...about];
    case 'person.delete':
      return [who, text(' deleted '), ...about];

    // ------------------------------------------- conversations and messages
    case 'session.create':
      return [who, text(' started '), ...about];
    case 'session.update':
      return [who, text(' edited the details of '), ...about];
    case 'session.delete':
      return [who, text(' deleted '), ...about];
    case 'message.create':
      return [who, text(' added '), ...about];
    case 'message.import': {
      const created = count(changes, 'created');
      return [
        who,
        text(
          ` imported ${created === null ? 'messages' : plural(created, 'message', 'messages')} into `,
        ),
        ...about,
      ];
    }
    case 'message.update':
      return [who, text(' edited '), ...about];
    case 'message.delete':
      return [who, text(' deleted '), ...about];

    // ----------------------------------------------------------- analysis
    case 'message.analyze':
      return [
        who,
        text(' analysed '),
        ...about,
        ...(changes.status === 'FAILED' ? [text('; the analysis failed')] : []),
      ];
    case 'session.analyze': {
      const attempted = count(changes, 'attempted');
      const failed = count(changes, 'failed') ?? 0;
      return [
        who,
        text(' analysed '),
        ...about,
        ...(attempted === null
          ? []
          : [
              text(
                `: ${plural(attempted, 'message', 'messages')}` +
                  (failed > 0 ? `, ${failed} of them failed` : ''),
              ),
            ]),
      ];
    }

    // ------------------------------------------------------ notes and tags
    case 'note.create':
      return [who, text(' added a note to '), ...about];
    case 'note.update':
      return [who, text(' edited a note on '), ...about];
    case 'note.delete':
      return [who, text(' deleted a note on '), ...about];
    case 'tag.create':
      return [who, text(' created a tag')];
    case 'message.tag':
      return [who, text(' changed the tags on '), ...about];

    // ------------------------------------------------------------ reports
    case 'report.request':
      return [who, text(' asked for '), ...about];
    // Salience made it; the account is whoever asked. An erased report is said
    // after the person, not in the middle of the sentence.
    case 'report.generate':
      return entry.subject?.exists === false
        ? [text('Salience made a report for '), who, text('; it has since been deleted')]
        : [text('Salience made '), ...about, text(' for '), who];
    case 'report.fail':
      return entry.subject?.exists === false
        ? [text('Salience could not make a report for '), who, text('; it has since been deleted')]
        : [text('Salience could not make '), ...about, text(' for '), who];
    case 'report.download':
      return [
        who,
        text(' downloaded '),
        ...about,
        ...(changes.own === false ? [text(', asked for by someone else')] : []),
      ];
    case 'report.delete':
      // Erased with its row (ADR-075), so there is nothing left to name.
      return [
        who,
        text(changes.own === false ? ' deleted someone else’s report' : ' deleted a report'),
      ];
    case 'report.clear': {
      const reports = count(changes, 'reports');
      return [
        who,
        text(
          reports === null
            ? ' deleted all of their reports'
            : ` deleted all of their reports (${reports})`,
        ),
      ];
    }
    case 'report.file_remove':
      return [
        who,
        text(' removed the file of a report that was withdrawn when what it described was deleted'),
      ];
  }
}

/** The sentence as plain text, for tests and for a screen reader's summary. */
export function sentenceText(segments: readonly Segment[]): string {
  return segments.map((segment) => segment.text).join('');
}
