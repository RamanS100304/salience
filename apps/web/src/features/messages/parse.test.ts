import { describe, expect, it } from 'vitest';

import { MAX_MESSAGE_LENGTH } from './schemas';
import { detectFormat, normaliseSpeaker, parseCsvRows, parseTranscript } from './parse';

describe('normaliseSpeaker', () => {
  it('accepts the vocabulary a real transcript uses', () => {
    expect(normaliseSpeaker('Client')).toBe('SUBJECT');
    expect(normaliseSpeaker('patient')).toBe('SUBJECT');
    expect(normaliseSpeaker('Counsellor')).toBe('COUNSELOR');
    expect(normaliseSpeaker('THERAPIST')).toBe('COUNSELOR');
    expect(normaliseSpeaker('note')).toBe('SYSTEM');
  });

  it('tolerates the punctuation a prefix carries', () => {
    expect(normaliseSpeaker('Subject:')).toBe('SUBJECT');
    expect(normaliseSpeaker('  C.  ')).toBe('COUNSELOR');
  });

  it('reports an unknown speaker rather than guessing', () => {
    expect(normaliseSpeaker('Interpreter')).toBeNull();
    expect(normaliseSpeaker('')).toBeNull();
    expect(normaliseSpeaker(null)).toBeNull();
  });
});

describe('parseCsvRows', () => {
  it('reads quoted fields containing commas and newlines', () => {
    const rows = parseCsvRows('speaker,content\nclient,"I said, quietly:\n  it is fine"');
    expect(rows).toHaveLength(2);
    expect(rows[1]?.[1]).toBe('I said, quietly:\n  it is fine');
  });

  it('unescapes doubled quotes', () => {
    expect(parseCsvRows('a,"he said ""no"""')[0]?.[1]).toBe('he said "no"');
  });

  it('reads a file written by Excel on Windows', () => {
    expect(parseCsvRows('a,b\r\nc,d\r\n')).toEqual([
      ['a', 'b'],
      ['c', 'd'],
    ]);
  });

  it('does not turn a trailing newline into an empty record', () => {
    expect(parseCsvRows('a,b\n')).toHaveLength(1);
  });
});

describe('detectFormat', () => {
  it('recognises JSON', () => {
    expect(detectFormat('[{"content":"hi"}]')).toBe('json');
    expect(detectFormat('  {"messages": []}  ')).toBe('json');
  });

  it('recognises a CSV by its header', () => {
    expect(detectFormat('speaker,content,sent_at\nclient,hello,')).toBe('csv');
  });

  it('falls back to plain text when JSON-looking input does not parse', () => {
    // A chat log can legitimately open with a brace; refusing it as bad JSON
    // would be worse than reading it as what it is.
    expect(detectFormat('{ not json at all')).toBe('text');
  });

  it('treats prose as text', () => {
    expect(detectFormat('Client: I have not slept.\nCounsellor: Since when?')).toBe('text');
  });
});

describe('parseTranscript — JSON', () => {
  it('reads an array of objects, with field aliases', () => {
    const result = parseTranscript(
      JSON.stringify([
        { role: 'client', text: 'I feel trapped.', timestamp: '2026-03-12T10:00:00Z' },
        { speaker: 'therapist', content: 'Tell me more.' },
      ]),
    );

    expect(result.format).toBe('json');
    expect(result.issues).toEqual([]);
    expect(result.messages).toEqual([
      {
        content: 'I feel trapped.',
        speaker: 'SUBJECT',
        sent_at: new Date('2026-03-12T10:00:00Z').toISOString(),
      },
      { content: 'Tell me more.', speaker: 'COUNSELOR', sent_at: null },
    ]);
  });

  it('reads the { messages: [...] } envelope the API itself uses', () => {
    const result = parseTranscript('{"messages":[{"content":"hello"}]}');
    expect(result.messages).toHaveLength(1);
  });

  it('reads an array of bare strings as subject turns', () => {
    const result = parseTranscript('["one","two"]');
    expect(result.messages.map((message) => message.speaker)).toEqual(['SUBJECT', 'SUBJECT']);
  });

  it('reports invalid JSON on line 1 rather than throwing', () => {
    const result = parseTranscript('[{"content":', 'json');
    expect(result.messages).toEqual([]);
    expect(result.issues[0]?.line).toBe(1);
  });

  it('rejects a shape that is not a list of turns', () => {
    const result = parseTranscript('{"person":"A"}', 'json');
    expect(result.messages).toEqual([]);
    expect(result.issues).toHaveLength(1);
  });
});

describe('parseTranscript — CSV', () => {
  it('maps header columns however they are named or cased', () => {
    const result = parseTranscript('Role,Message,Sent At\nclient,I feel trapped.,2026-03-12T10:00');
    expect(result.format).toBe('csv');
    expect(result.messages[0]?.speaker).toBe('SUBJECT');
    expect(result.messages[0]?.content).toBe('I feel trapped.');
    expect(result.messages[0]?.sent_at).not.toBeNull();
  });

  it('reads a headerless two-column file positionally as speaker, content', () => {
    const result = parseTranscript('client,I feel trapped.\ntherapist,Since when?', 'csv');
    expect(result.messages).toEqual([
      { content: 'I feel trapped.', speaker: 'SUBJECT', sent_at: null },
      { content: 'Since when?', speaker: 'COUNSELOR', sent_at: null },
    ]);
  });

  it('reads a headerless single column as message text', () => {
    const result = parseTranscript('I feel trapped.\nSince when?', 'csv');
    expect(result.messages).toHaveLength(2);
    expect(result.messages[0]?.speaker).toBe('SUBJECT');
  });

  it('refuses a wide headerless file instead of guessing at its columns', () => {
    const result = parseTranscript('a,b,c,d\ne,f,g,h', 'csv');
    expect(result.messages).toEqual([]);
    expect(result.issues[0]?.message).toContain('header');
  });

  it('imports the good rows and names the bad ones by line number', () => {
    const result = parseTranscript(
      ['speaker,content', 'client,first', 'client,', 'interpreter,third', 'client,fourth'].join(
        '\n',
      ),
    );

    expect(result.messages.map((message) => message.content)).toEqual(['first', 'fourth']);
    expect(result.issues.map((issue) => issue.line)).toEqual([3, 4]);
  });
});

describe('parseTranscript — plain text', () => {
  it('reads one turn per line and honours a recognised prefix', () => {
    const result = parseTranscript('Client: I have not slept.\nCounsellor: Since when?');
    expect(result.messages).toEqual([
      { content: 'I have not slept.', speaker: 'SUBJECT', sent_at: null },
      { content: 'Since when?', speaker: 'COUNSELOR', sent_at: null },
    ]);
  });

  it('leaves a colon that belongs to the sentence alone', () => {
    // "I told him" is not a speaker, so the whole line is one subject turn.
    const result = parseTranscript('I told him: it is fine');
    expect(result.messages).toEqual([
      { content: 'I told him: it is fine', speaker: 'SUBJECT', sent_at: null },
    ]);
  });

  it('ignores blank lines without counting them as turns', () => {
    const result = parseTranscript('one\n\n\ntwo\n');
    expect(result.messages).toHaveLength(2);
  });
});

describe('parseTranscript — speaker normalisation is reported, not silent', () => {
  it('names a synonym it accepted, and what it became', () => {
    // The case that read as a bug in the first acceptance run: "Therapist" is a
    // speaker this platform recognises, so the row imports — but the preview
    // has to say so, or an accepted synonym is indistinguishable from an
    // ignored one.
    const result = parseTranscript(
      ['speaker,content', 'Therapist,Since when?', 'Client,Three weeks.'].join('\n'),
    );

    expect(result.messages).toHaveLength(2);
    expect(result.normalisedSpeakers).toEqual([
      { from: 'Therapist', to: 'COUNSELOR', rows: 1 },
      { from: 'Client', to: 'SUBJECT', rows: 1 },
    ]);
  });

  it('counts the rows each synonym covered', () => {
    const result = parseTranscript(
      ['speaker,content', 'client,one', 'client,two', 'client,three'].join('\n'),
    );
    expect(result.normalisedSpeakers).toEqual([{ from: 'client', to: 'SUBJECT', rows: 3 }]);
  });

  it('says nothing when the file already used the platform\u2019s own words', () => {
    const result = parseTranscript(['speaker,content', 'SUBJECT,one', 'counselor,two'].join('\n'));
    expect(result.messages).toHaveLength(2);
    expect(result.normalisedSpeakers).toEqual([]);
  });

  it('reports nothing for a row it refused', () => {
    const result = parseTranscript(['speaker,content', 'Interpreter,one'].join('\n'));
    expect(result.messages).toEqual([]);
    expect(result.normalisedSpeakers).toEqual([]);
    expect(result.issues[0]?.message).toContain('not a speaker this platform recognises');
  });

  it('reports the prefix form from a pasted chat log too', () => {
    const result = parseTranscript('Client: I have not slept.\nCounsellor: Since when?');
    expect(result.normalisedSpeakers).toEqual([
      { from: 'Client', to: 'SUBJECT', rows: 1 },
      { from: 'Counsellor', to: 'COUNSELOR', rows: 1 },
    ]);
  });
});

describe('parseTranscript — validation', () => {
  it('rejects a row whose timestamp cannot be read, rather than dating it today', () => {
    // Silently defaulting would date a March transcript to now, and every
    // analytics bucket reads sent_at.
    const result = parseTranscript('speaker,content,sent_at\nclient,hello,last Tuesday-ish');
    expect(result.messages).toEqual([]);
    expect(result.issues[0]?.message).toContain('date and time');
  });

  it('rejects a turn longer than the column allows', () => {
    const long = 'x'.repeat(MAX_MESSAGE_LENGTH + 1);
    const result = parseTranscript(JSON.stringify([{ content: long }]), 'json');
    expect(result.messages).toEqual([]);
    expect(result.issues).toHaveLength(1);
  });

  it('stops at the import ceiling and says so', () => {
    const result = parseTranscript(
      JSON.stringify(Array.from({ length: 5_002 }, (_, index) => ({ content: `t${index}` }))),
      'json',
    );
    expect(result.messages).toHaveLength(5_000);
    expect(result.issues[0]?.message).toContain('5,000');
  });

  it('reports nothing for empty input', () => {
    const result = parseTranscript('   ');
    expect(result.messages).toEqual([]);
    expect(result.issues).toEqual([]);
    expect(result.rowsSeen).toBe(0);
  });
});
