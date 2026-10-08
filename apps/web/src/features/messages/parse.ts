import type { MessageCreate, Speaker } from '@/types/api';

import { MAX_MESSAGE_LENGTH } from './schemas';

/**
 * Turning a file or a pasted block of text into the one shape the API takes.
 *
 * Parsing belongs here rather than on the server, and that is a decision rather
 * than a convenience. `POST /sessions/{id}/messages:bulk` accepts exactly one
 * structure — a list of `{content, speaker, sent_at}` — and the API stays
 * deliberately ignorant of CSV, JSON and pasted chat logs. Three formats parsed
 * server-side would be three code paths, three sets of error messages nobody
 * can act on because the file is on the user's machine, and a permanent
 * temptation to add a fourth. Parsed in the browser, a malformed row is
 * reported next to the line number it came from, before anything is sent.
 *
 * Nothing here throws. A transcript that is half broken should import its good
 * half and *tell the user precisely which lines it refused*, because the
 * alternative — refusing the file — leaves someone hand-editing a CSV to find
 * one bad row.
 */

export type TranscriptFormat = 'json' | 'csv' | 'text';

export interface ParseIssue {
  /** 1-based, and counted in the source the user is looking at. */
  line: number;
  message: string;
}

/**
 * A speaker the file named one way and this platform stores another way.
 *
 * Reported so the preview can *show* the mapping. The importer is deliberately
 * generous — "Therapist" means the counsellor and refusing the file over a
 * synonym helps nobody — but a mapping the user cannot see is indistinguishable
 * from the importer ignoring them. Naming it turns a surprise into an
 * explanation, and lets someone who disagrees fix the file before importing.
 */
export interface SpeakerNormalisation {
  /** Exactly as written in the file, first spelling seen. */
  from: string;
  to: Speaker;
  rows: number;
}

export interface ParsedTranscript {
  format: TranscriptFormat;
  messages: MessageCreate[];
  issues: ParseIssue[];
  /** Rows the parser saw, whether or not they survived validation. */
  rowsSeen: number;
  /** Speakers that were accepted under a different name — see above. */
  normalisedSpeakers: SpeakerNormalisation[];
}

/**
 * A single import is capped well below anything that would be pasted by hand.
 *
 * The API caps one *request* at 500 and the client chunks to fit; this is the
 * cap on the whole operation. Without it, a mis-selected 200MB file becomes a
 * browser tab that stops responding rather than an error message.
 */
export const MAX_IMPORT_MESSAGES = 5_000;

// ------------------------------------------------------------- vocabulary --

/**
 * Speaker aliases seen in real transcripts.
 *
 * Generous on input and exact on output. A transcript that says "Client" means
 * SUBJECT, and refusing the file over a synonym helps nobody — but the value
 * stored is always one of the three the enum allows.
 */
const SPEAKER_ALIASES: Record<string, Speaker> = {
  subject: 'SUBJECT',
  client: 'SUBJECT',
  patient: 'SUBJECT',
  person: 'SUBJECT',
  user: 'SUBJECT',
  speaker: 'SUBJECT',
  p: 'SUBJECT',
  s: 'SUBJECT',
  counselor: 'COUNSELOR',
  counsellor: 'COUNSELOR',
  therapist: 'COUNSELOR',
  clinician: 'COUNSELOR',
  practitioner: 'COUNSELOR',
  coach: 'COUNSELOR',
  advisor: 'COUNSELOR',
  c: 'COUNSELOR',
  t: 'COUNSELOR',
  system: 'SYSTEM',
  note: 'SYSTEM',
  bot: 'SYSTEM',
  assistant: 'SYSTEM',
};

/** `null` when the value is present but unrecognised, so the caller can say so. */
export function normaliseSpeaker(value: string | null | undefined): Speaker | null {
  if (value === null || value === undefined) return null;
  const key = value
    .trim()
    .toLowerCase()
    .replace(/[.:]+$/, '');
  if (key === '') return null;
  return SPEAKER_ALIASES[key] ?? null;
}

const CONTENT_KEYS = ['content', 'text', 'message', 'body', 'utterance', 'line'];
const SPEAKER_KEYS = ['speaker', 'role', 'author', 'from', 'who', 'sender'];
const SENT_AT_KEYS = ['sent_at', 'sentat', 'timestamp', 'time', 'datetime', 'date', 'at'];

function pick(row: Record<string, unknown>, keys: readonly string[]): unknown {
  for (const key of keys) {
    if (row[key] !== undefined && row[key] !== null && row[key] !== '') return row[key];
  }
  return undefined;
}

// ---------------------------------------------------------------- CSV ------

/**
 * An RFC 4180 reader.
 *
 * Written rather than imported, because the whole of what this needs is quoted
 * fields, doubled quotes, and newlines inside quotes — and a CSV dependency
 * brings a parser, a writer, a stream API and a type package for three
 * behaviours. It handles CRLF, because the files come from Excel on Windows.
 */
export function parseCsvRows(input: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = '';
  let quoted = false;
  let index = 0;

  const push = () => {
    row.push(field);
    field = '';
  };
  const endRow = () => {
    push();
    rows.push(row);
    row = [];
  };

  while (index < input.length) {
    const character = input[index];

    if (quoted) {
      if (character === '"') {
        if (input[index + 1] === '"') {
          field += '"';
          index += 2;
          continue;
        }
        quoted = false;
        index += 1;
        continue;
      }
      field += character;
      index += 1;
      continue;
    }

    if (character === '"' && field === '') {
      quoted = true;
      index += 1;
      continue;
    }
    if (character === ',') {
      push();
      index += 1;
      continue;
    }
    if (character === '\r') {
      // Swallow CRLF as one terminator; a lone CR also ends the row.
      if (input[index + 1] === '\n') index += 1;
      endRow();
      index += 1;
      continue;
    }
    if (character === '\n') {
      endRow();
      index += 1;
      continue;
    }

    field += character;
    index += 1;
  }

  // A file that does not end in a newline still has a final row.
  if (field !== '' || row.length > 0) endRow();

  // Drop rows that are entirely empty — a trailing newline is not a record.
  return rows.filter((entry) => entry.some((value) => value.trim() !== ''));
}

function headerIndex(header: string[], keys: readonly string[]): number {
  return header.findIndex((name) => keys.includes(name.trim().toLowerCase().replace(/\s+/g, '_')));
}

// -------------------------------------------------------------- detection --

/** Best guess at what was pasted, used when the user has not chosen a format. */
export function detectFormat(input: string): TranscriptFormat {
  const trimmed = input.trim();
  if (trimmed === '') return 'text';

  if (trimmed.startsWith('[') || trimmed.startsWith('{')) {
    try {
      JSON.parse(trimmed);
      return 'json';
    } catch {
      // Looks like JSON and is not. Fall through: the CSV and text readers will
      // produce something, and reporting "invalid JSON" for a chat log that
      // happens to start with a brace would be worse than parsing it as text.
    }
  }

  const firstLine = trimmed.split(/\r?\n/, 1)[0] ?? '';
  const header = parseCsvRows(firstLine)[0] ?? [];
  if (header.length >= 2 && headerIndex(header, CONTENT_KEYS) !== -1) return 'csv';
  if (header.length >= 2 && firstLine.includes(',')) return 'csv';

  return 'text';
}

// ------------------------------------------------------------- collection --

interface DraftRow {
  line: number;
  content: unknown;
  speaker: unknown;
  sentAt: unknown;
}

/**
 * Validate one collected row into a `MessageCreate`, or into an issue.
 *
 * An unparseable timestamp rejects the row rather than falling back to "now".
 * Defaulting it would date a March transcript to today, and every analytics
 * bucket in M6 reads `sent_at` — so the quiet version of this failure is a
 * chart that is wrong in a way nobody can see.
 */
function validate(
  row: DraftRow,
  issues: ParseIssue[],
  normalised: Map<string, SpeakerNormalisation>,
): MessageCreate | null {
  const content = typeof row.content === 'string' ? row.content.trim() : '';

  if (content === '') {
    issues.push({ line: row.line, message: 'No message text on this row.' });
    return null;
  }
  if (content.length > MAX_MESSAGE_LENGTH) {
    issues.push({
      line: row.line,
      message: `That message is ${content.length.toLocaleString()} characters; the limit is ${MAX_MESSAGE_LENGTH.toLocaleString()}.`,
    });
    return null;
  }

  const rawSpeaker = row.speaker === undefined || row.speaker === null ? null : String(row.speaker);
  const speaker = normaliseSpeaker(rawSpeaker);
  if (rawSpeaker !== null && rawSpeaker.trim() !== '' && speaker === null) {
    issues.push({
      line: row.line,
      message: `“${rawSpeaker.trim()}” is not a speaker this platform recognises.`,
    });
    return null;
  }

  if (speaker !== null && rawSpeaker !== null) {
    const written = rawSpeaker.trim().replace(/[.:]+$/, '');
    // Only a genuine rename is worth reporting; "COUNSELOR" and "counselor" are
    // the same word and saying so would bury the mappings that matter.
    if (written !== '' && written.toLowerCase() !== speaker.toLowerCase()) {
      const key = `${written.toLowerCase()}→${speaker}`;
      const existing = normalised.get(key);
      if (existing) existing.rows += 1;
      else normalised.set(key, { from: written, to: speaker, rows: 1 });
    }
  }

  let sentAt: string | null = null;
  if (row.sentAt !== undefined && row.sentAt !== null && String(row.sentAt).trim() !== '') {
    const parsed = new Date(String(row.sentAt).trim());
    if (Number.isNaN(parsed.getTime())) {
      issues.push({
        line: row.line,
        message: `“${String(row.sentAt).trim()}” is not a date and time this can read.`,
      });
      return null;
    }
    sentAt = parsed.toISOString();
  }

  return { content, speaker: speaker ?? 'SUBJECT', sent_at: sentAt };
}

// ----------------------------------------------------------------- parsers --

function parseJson(input: string, issues: ParseIssue[]): DraftRow[] {
  let payload: unknown;
  try {
    payload = JSON.parse(input);
  } catch (error) {
    issues.push({
      line: 1,
      message: `This is not valid JSON. ${error instanceof Error ? error.message : ''}`.trim(),
    });
    return [];
  }

  // Both the bare array and the `{ "messages": [...] }` envelope the API's own
  // bulk endpoint accepts, because someone will paste one of each.
  const items = Array.isArray(payload)
    ? payload
    : payload &&
        typeof payload === 'object' &&
        Array.isArray((payload as { messages?: unknown }).messages)
      ? (payload as { messages: unknown[] }).messages
      : null;

  if (items === null) {
    issues.push({
      line: 1,
      message: 'Expected an array of messages, or an object with a "messages" array.',
    });
    return [];
  }

  return items.map((item, index) => {
    const line = index + 1;
    if (typeof item === 'string') return { line, content: item, speaker: null, sentAt: null };
    if (item === null || typeof item !== 'object') {
      return { line, content: '', speaker: null, sentAt: null };
    }

    const row = item as Record<string, unknown>;
    return {
      line,
      content: pick(row, CONTENT_KEYS),
      speaker: pick(row, SPEAKER_KEYS),
      sentAt: pick(row, SENT_AT_KEYS),
    };
  });
}

function parseCsv(input: string, issues: ParseIssue[]): DraftRow[] {
  const rows = parseCsvRows(input);
  if (rows.length === 0) return [];

  const header = rows[0] ?? [];
  const contentColumn = headerIndex(header, CONTENT_KEYS);
  const hasHeader = contentColumn !== -1;

  if (!hasHeader && header.length > 3) {
    issues.push({
      line: 1,
      message:
        'No header row found, and there are more than three columns. Add a header naming at least a "content" column.',
    });
    return [];
  }

  // Without a header the columns are read positionally as speaker, content,
  // sent_at — the order these transcripts are almost always written in — and a
  // single column is read as the message text.
  const columns = hasHeader
    ? {
        content: contentColumn,
        speaker: headerIndex(header, SPEAKER_KEYS),
        sentAt: headerIndex(header, SENT_AT_KEYS),
      }
    : header.length === 1
      ? { content: 0, speaker: -1, sentAt: -1 }
      : { content: 1, speaker: 0, sentAt: header.length > 2 ? 2 : -1 };

  const body = hasHeader ? rows.slice(1) : rows;
  const offset = hasHeader ? 2 : 1;

  return body.map((row, index) => ({
    line: index + offset,
    content: columns.content === -1 ? undefined : row[columns.content],
    speaker: columns.speaker === -1 ? undefined : row[columns.speaker],
    sentAt: columns.sentAt === -1 ? undefined : row[columns.sentAt],
  }));
}

/**
 * One turn per line, with an optional `Speaker:` prefix.
 *
 * The prefix is only treated as a speaker when it is one this platform
 * recognises. Otherwise the colon belongs to the sentence — "I told him: it is
 * fine" is one turn by the subject, not a turn by someone called "I told him".
 */
function parseText(input: string): DraftRow[] {
  return input
    .split(/\r?\n/)
    .map((raw, index) => ({ raw, line: index + 1 }))
    .filter(({ raw }) => raw.trim() !== '')
    .map(({ raw, line }) => {
      const match = /^\s*([A-Za-z][A-Za-z ]{0,20}?)\s*:\s*(.*)$/.exec(raw);
      if (match && normaliseSpeaker(match[1]) !== null) {
        return { line, content: match[2], speaker: match[1], sentAt: null };
      }
      return { line, content: raw, speaker: null, sentAt: null };
    });
}

// ------------------------------------------------------------------ entry --

export function parseTranscript(
  input: string,
  format: TranscriptFormat | 'auto' = 'auto',
): ParsedTranscript {
  const resolved = format === 'auto' ? detectFormat(input) : format;
  const issues: ParseIssue[] = [];

  const rows =
    resolved === 'json'
      ? parseJson(input, issues)
      : resolved === 'csv'
        ? parseCsv(input, issues)
        : parseText(input);

  const messages: MessageCreate[] = [];
  const normalised = new Map<string, SpeakerNormalisation>();
  for (const row of rows) {
    if (messages.length >= MAX_IMPORT_MESSAGES) {
      issues.push({
        line: row.line,
        message: `This import stops at ${MAX_IMPORT_MESSAGES.toLocaleString()} messages. Split the transcript and import it in parts.`,
      });
      break;
    }
    const message = validate(row, issues, normalised);
    if (message) messages.push(message);
  }

  return {
    format: resolved,
    messages,
    issues,
    rowsSeen: rows.length,
    normalisedSpeakers: [...normalised.values()],
  };
}
