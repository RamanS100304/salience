import type { AuditActionName } from '@/types/api';

/**
 * The audit trail's actions in plain words, and the groups the "What" filter
 * offers (ADR-082).
 *
 * Every action the API can name has a label here: `ACTION_LABELS` is a
 * `Record` over the contract's closed `AuditActionName`, so an action added to
 * the API stops the build until it is worded, as an emotion does (ADR-015).
 * Each action sits in exactly one group (`vocabulary.test.ts`).
 */

/** What an action is, as the "What" filter lists it: a short noun phrase. */
export const ACTION_LABELS: Record<AuditActionName, string> = {
  'auth.register': 'Account created',
  'auth.login': 'Signed in',
  'auth.login_failed': 'Sign-in failed',
  'auth.login_locked': 'Sign-in while locked',
  'auth.logout': 'Signed out',
  'auth.token_refreshed': 'Sign-in renewed automatically',
  'auth.token_reuse_detected': 'Signed out by a security check',
  'auth.password_reset_requested': 'Password reset asked for',
  'auth.password_reset_completed': 'Password reset',
  'auth.password_changed': 'Password changed',
  'auth.session_revoked': 'Device signed out',
  'person.create': 'Person added',
  'person.update': 'Person edited',
  'person.delete': 'Person deleted',
  'session.create': 'Conversation started',
  'session.update': 'Conversation edited',
  'session.delete': 'Conversation deleted',
  'message.create': 'Message added',
  'message.import': 'Messages imported',
  'message.update': 'Message edited',
  'message.delete': 'Message deleted',
  'message.analyze': 'Message analysed',
  'session.analyze': 'Conversation analysed',
  'note.create': 'Note added',
  'note.update': 'Note edited',
  'note.delete': 'Note deleted',
  'tag.create': 'Tag created',
  'message.tag': 'Tags changed on a message',
  'report.request': 'Report asked for',
  'report.generate': 'Report made',
  'report.fail': 'Report could not be made',
  'report.download': 'Report downloaded',
  'report.file_remove': 'Withdrawn report’s file removed',
  'report.delete': 'Report deleted',
  'report.clear': 'All own reports deleted',
};

export type ActionGroupId =
  'access' | 'people' | 'conversations' | 'analysis' | 'notes' | 'reports';

export interface ActionGroup {
  id: ActionGroupId;
  label: string;
  actions: readonly AuditActionName[];
}

export const ACTION_GROUPS: readonly ActionGroup[] = [
  {
    id: 'access',
    label: 'Sign-in and accounts',
    actions: [
      'auth.login',
      'auth.logout',
      'auth.login_failed',
      'auth.login_locked',
      'auth.register',
      'auth.password_changed',
      'auth.password_reset_requested',
      'auth.password_reset_completed',
      'auth.session_revoked',
      'auth.token_reuse_detected',
      'auth.token_refreshed',
    ],
  },
  {
    id: 'people',
    label: 'People',
    actions: ['person.create', 'person.update', 'person.delete'],
  },
  {
    id: 'conversations',
    label: 'Conversations and messages',
    actions: [
      'session.create',
      'session.update',
      'session.delete',
      'message.create',
      'message.import',
      'message.update',
      'message.delete',
    ],
  },
  {
    id: 'analysis',
    label: 'Analysis',
    actions: ['message.analyze', 'session.analyze'],
  },
  {
    id: 'notes',
    label: 'Notes and tags',
    actions: ['note.create', 'note.update', 'note.delete', 'tag.create', 'message.tag'],
  },
  {
    id: 'reports',
    label: 'Reports',
    actions: [
      'report.request',
      'report.generate',
      'report.fail',
      'report.download',
      'report.delete',
      'report.clear',
      'report.file_remove',
    ],
  },
];

/** The renewals hidden unless asked for: one every fifteen minutes of use. */
export const RENEWAL: AuditActionName = 'auth.token_refreshed';

export const ALL_ACTIONS = Object.keys(ACTION_LABELS) as AuditActionName[];

export function isAction(value: string): value is AuditActionName {
  return Object.hasOwn(ACTION_LABELS, value);
}

export function groupById(id: string): ActionGroup | undefined {
  return ACTION_GROUPS.find((group) => group.id === id);
}
