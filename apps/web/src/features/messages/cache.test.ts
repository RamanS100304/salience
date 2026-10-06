import { describe, expect, it } from 'vitest';

import type { TranscriptMessage, TranscriptPage } from '@/types/api';

import { type TranscriptData, loadedMessages, patchMessage, withMessageUpdate } from './cache';

const T0 = '2026-03-01T10:00:00.000Z';
const T2 = '2026-03-01T10:10:00.000Z';

function message(overrides: Partial<TranscriptMessage> = {}): TranscriptMessage {
  return {
    id: 'm-1',
    session_id: 's-1',
    sequence_no: 1,
    speaker: 'SUBJECT',
    content: 'I feel trapped and exhausted.',
    sent_at: T0,
    created_at: T0,
    updated_at: T0,
    ...overrides,
  };
}

function transcript(...pages: TranscriptMessage[][]): TranscriptData {
  const built: TranscriptPage[] = pages.map((items, index) => ({
    items,
    meta: {
      has_more: index < pages.length - 1,
      limit: 50,
      next_cursor: index < pages.length - 1 ? `cursor-${index + 1}` : null,
    },
  }));
  return { pages: built, pageParams: built.map((_, index) => (index === 0 ? null : `c-${index}`)) };
}

const two = () =>
  transcript(
    [message({ id: 'm-1', sequence_no: 1 })],
    [message({ id: 'm-2', sequence_no: 2, note_count: 2 })],
  );

describe('patchMessage', () => {
  it('returns the same object when the id is unknown', () => {
    const data = two();
    expect(patchMessage(data, 'missing', (m) => ({ ...m, note_count: 9 }))).toBe(data);
  });

  it('returns the same object when the transform changes nothing', () => {
    const data = two();
    expect(patchMessage(data, 'm-1', (m) => m)).toBe(data);
  });

  it('passes undefined through', () => {
    expect(patchMessage(undefined, 'm-1', (m) => m)).toBeUndefined();
  });

  it('leaves untouched pages and items referentially equal', () => {
    const data = two();
    const next = patchMessage(data, 'm-2', (m) => ({ ...m, note_count: 3 }));
    expect(next?.pages[0]).toBe(data.pages[0]);
    expect(next?.pages[1]?.items[0]?.note_count).toBe(3);
    expect(next?.pageParams).toBe(data.pageParams);
  });
});

describe('withMessageUpdate', () => {
  it('keeps the analysis, tags and note count the edit response does not mention', () => {
    const analysed = message({
      id: 'm-1',
      note_count: 3,
      tags: [
        {
          id: 't-1',
          name: 'follow-up',
          color: 'BLUE',
          tagged_at: T0,
          tagged_by: { id: 'u-1', full_name: 'Asha Rao', role: 'REVIEWER' },
        },
      ],
      analysis: {
        id: 'p-1',
        message_id: 'm-1',
        status: 'PENDING',
        created_at: T0,
        completed_at: null,
        latency_ms: null,
        error: null,
        result: null,
        models: {} as never,
      },
    });
    const data = transcript([analysed]);

    // What `PATCH /messages/{id}` returns: a plain message.
    const edited = message({ id: 'm-1', content: 'Edited text', updated_at: T2 });
    const merged = loadedMessages(withMessageUpdate(data, edited))[0];

    expect(merged?.content).toBe('Edited text');
    expect(merged?.updated_at).toBe(T2);
    expect(merged?.analysis?.id).toBe('p-1');
    expect(merged?.tags).toHaveLength(1);
    expect(merged?.note_count).toBe(3);
  });
});
