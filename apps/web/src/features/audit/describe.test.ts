import { describe, expect, it } from 'vitest';

import type { AuditActionName, AuditEntry, AuditSubject } from '@/types/api';

import { actorLabel, describeEntry, sentenceText } from './describe';
import { ALL_ACTIONS } from './vocabulary';

const PERSON = '0192f8c1-1111-7000-8000-000000000001';
const SESSION = '0192f8c1-1111-7000-8000-000000000002';
const MESSAGE = '0192f8c1-1111-7000-8000-000000000003';

const RITA = {
  id: '0192f8c1-1111-7000-8000-00000000000a',
  full_name: 'Rita Researcher',
  role: 'RESEARCHER',
  email: 'researcher@salience.example.com',
} as const;

function entry(action: AuditActionName, overrides: Partial<AuditEntry> = {}): AuditEntry {
  return {
    id: '0192f8c1-1111-7000-8000-0000000000ff',
    created_at: '2026-11-13T09:30:00Z',
    action,
    actor: RITA,
    no_account: null,
    subject: null,
    entity_type: null,
    entity_id: null,
    ip_address: '127.0.0.1',
    user_agent: 'Chrome on Windows',
    changes: {},
    ...overrides,
  };
}

function subject(overrides: Partial<AuditSubject>): AuditSubject {
  return {
    kind: 'person',
    id: PERSON,
    name: null,
    exists: true,
    deleted: null,
    person_id: null,
    person_code: null,
    session_id: null,
    session_title: null,
    sequence_no: null,
    report_scope: null,
    ...overrides,
  };
}

const say = (value: AuditEntry) => sentenceText(describeEntry(value));

const demoA = subject({
  kind: 'person',
  id: PERSON,
  name: 'Demo A',
  person_id: PERSON,
  person_code: 'Demo A',
});
const nightCall = subject({
  kind: 'conversation',
  id: SESSION,
  name: 'Night call',
  person_id: PERSON,
  person_code: 'Demo A',
  session_id: SESSION,
  session_title: 'Night call',
});
const turnFour = subject({
  kind: 'message',
  id: MESSAGE,
  person_id: PERSON,
  person_code: 'Demo A',
  session_id: SESSION,
  session_title: 'Night call',
  sequence_no: 4,
});

describe('every action reads as a sentence', () => {
  it.each(ALL_ACTIONS)('%s', (action) => {
    const sentence = say(entry(action, { subject: turnFour }));
    expect(sentence.length).toBeGreaterThan(10);
    // Never the raw code, never "undefined" or "null" in the words.
    expect(sentence).not.toContain(action);
    expect(sentence).not.toMatch(/undefined|null|\[object/);
  });
});

describe('who', () => {
  it('names the account, someone without one, or Salience', () => {
    expect(actorLabel(entry('auth.login'))).toBe('Rita Researcher');
    expect(actorLabel(entry('auth.login_failed', { actor: null, no_account: 'anonymous' }))).toBe(
      'Someone without an account',
    );
    expect(actorLabel(entry('report.file_remove', { actor: null, no_account: 'system' }))).toBe(
      'Salience',
    );
  });
});

describe('sign-in', () => {
  it('a sign-in, and one that asked to stay signed in', () => {
    expect(say(entry('auth.login'))).toBe('Rita Researcher signed in');
    expect(say(entry('auth.login', { changes: { remember_me: true } }))).toBe(
      'Rita Researcher signed in, and asked to stay signed in',
    );
  });

  it('a failed sign-in names the account tried, not as the one who tried', () => {
    expect(
      say(entry('auth.login_failed', { changes: { reason: 'bad_password', locked: true } })),
    ).toBe(
      'Someone tried to sign in as Rita Researcher with a wrong password; the account is now locked for a while',
    );
    expect(say(entry('auth.login_failed', { changes: { reason: 'account_disabled' } }))).toBe(
      'Someone tried to sign in as Rita Researcher, but the account is switched off',
    );
  });

  it('never shows the address typed for an account that does not exist', () => {
    const attempt = entry('auth.login_failed', {
      actor: null,
      no_account: 'anonymous',
      changes: { email: 'ravi@exampel.com', reason: 'unknown_account' },
    });
    expect(say(attempt)).toBe('Someone tried to sign in with an email address that has no account');
  });

  it('signing out everywhere', () => {
    expect(say(entry('auth.logout', { changes: { all_sessions: true } }))).toBe(
      'Rita Researcher signed out on every device',
    );
  });
});

describe('what it was about', () => {
  it('links a person, conversation or message that can still be opened', () => {
    const added = describeEntry(entry('person.create', { subject: demoA }));
    expect(added).toContainEqual({ kind: 'link', text: 'Demo A', href: `/persons/${PERSON}` });

    const started = describeEntry(entry('session.create', { subject: nightCall }));
    expect(sentenceText(started)).toBe(
      'Rita Researcher started the conversation “Night call” (Demo A)',
    );
    expect(started).toContainEqual({
      kind: 'link',
      text: '“Night call”',
      href: `/persons/${PERSON}/sessions/${SESSION}`,
    });

    const noted = describeEntry(entry('note.create', { subject: turnFour }));
    expect(sentenceText(noted)).toBe(
      'Rita Researcher added a note to message 4 in “Night call” (Demo A)',
    );
    expect(noted).toContainEqual({
      kind: 'link',
      text: 'message 4',
      href: `/persons/${PERSON}/sessions/${SESSION}?turn=4`,
    });
  });

  it('names a deleted person, links nothing, and does not say it twice', () => {
    const gone = { ...demoA, name: 'Demo B', exists: false, deleted: 'person' as const };
    const deleted = describeEntry(entry('person.delete', { subject: gone }));
    expect(sentenceText(deleted)).toBe('Rita Researcher deleted the person Demo B');
    expect(deleted.some((segment) => segment.kind === 'link')).toBe(false);
    expect(say(entry('person.create', { subject: gone }))).toBe(
      'Rita Researcher added the person Demo B — the person has since been deleted',
    );
  });

  it('says which record was deleted: not the message, when it was the person', () => {
    const behindDeletedPerson = { ...turnFour, exists: false, deleted: 'person' as const };
    const noted = describeEntry(entry('note.create', { subject: behindDeletedPerson }));
    expect(sentenceText(noted)).toBe(
      'Rita Researcher added a note to message 4 in “Night call” (Demo A) — the person has since been deleted',
    );
    expect(noted.some((segment) => segment.kind === 'link')).toBe(false);
    const inDeletedConversation = { ...turnFour, exists: false, deleted: 'conversation' as const };
    expect(say(entry('message.create', { subject: inDeletedConversation }))).toBe(
      'Rita Researcher added message 4 in “Night call” (Demo A) — the conversation has since been deleted',
    );
    const deletedMessage = { ...turnFour, exists: false, deleted: 'message' as const };
    expect(say(entry('message.delete', { subject: deletedMessage }))).toBe(
      'Rita Researcher deleted message 4 in “Night call” (Demo A)',
    );
  });

  it('a note on a message that cannot be found', () => {
    const lost = subject({ kind: 'message', id: MESSAGE, exists: false });
    expect(say(entry('note.delete', { subject: lost }))).toBe(
      'Rita Researcher deleted a note on a message — it can no longer be opened',
    );
  });

  it('imports, analyses and their counts', () => {
    expect(say(entry('message.import', { subject: nightCall, changes: { created: 12 } }))).toBe(
      'Rita Researcher imported 12 messages into the conversation “Night call” (Demo A)',
    );
    expect(
      say(entry('session.analyze', { subject: nightCall, changes: { attempted: 5, failed: 1 } })),
    ).toBe(
      'Rita Researcher analysed the conversation “Night call” (Demo A): 5 messages, 1 of them failed',
    );
    expect(
      say(entry('message.analyze', { subject: turnFour, changes: { status: 'FAILED' } })),
    ).toBe('Rita Researcher analysed message 4 in “Night call” (Demo A); the analysis failed');
  });

  it('a tag is never named', () => {
    const tagged = subject({ kind: 'tag', name: null, exists: null });
    expect(say(entry('tag.create', { subject: tagged }))).toBe('Rita Researcher created a tag');
  });
});

describe('reports', () => {
  const onNightCall = subject({
    kind: 'report',
    person_code: 'Demo A',
    session_title: 'Night call',
    report_scope: 'SESSION',
  });

  it('a report still there, linked to everyone’s reports', () => {
    const asked = describeEntry(entry('report.request', { subject: onNightCall }));
    expect(sentenceText(asked)).toBe('Rita Researcher asked for a report on “Night call” (Demo A)');
    expect(asked).toContainEqual({
      kind: 'link',
      text: 'a report',
      href: '/reports?everyone=true',
    });
  });

  it('made by Salience, for whoever asked', () => {
    expect(say(entry('report.generate', { subject: onNightCall }))).toBe(
      'Salience made a report on “Night call” (Demo A) for Rita Researcher',
    );
    expect(
      say(entry('report.fail', { subject: subject({ kind: 'report', person_code: 'Demo A' }) })),
    ).toBe('Salience could not make a report on Demo A for Rita Researcher');
  });

  it('an erased report', () => {
    const erased = subject({ kind: 'report', exists: false, deleted: 'report' });
    // Found on Raman's app: "Salience made a report that has since been deleted
    // for Rita Researcher" read as if the deletion came first.
    expect(say(entry('report.generate', { subject: erased }))).toBe(
      'Salience made a report for Rita Researcher; it has since been deleted',
    );
    expect(say(entry('report.fail', { subject: erased }))).toBe(
      'Salience could not make a report for Rita Researcher; it has since been deleted',
    );
    expect(say(entry('report.delete', { subject: erased }))).toBe(
      'Rita Researcher deleted a report',
    );
    expect(say(entry('report.delete', { subject: erased, changes: { own: false } }))).toBe(
      'Rita Researcher deleted someone else’s report',
    );
    expect(say(entry('report.download', { subject: erased }))).toBe(
      'Rita Researcher downloaded a report that has since been deleted',
    );
    expect(say(entry('report.clear', { changes: { reports: 3 } }))).toBe(
      'Rita Researcher deleted all of their reports (3)',
    );
  });
});
