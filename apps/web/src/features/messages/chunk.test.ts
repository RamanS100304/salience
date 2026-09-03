import { describe, expect, it } from 'vitest';

import type { MessageCreate } from '@/types/api';

import { MAX_BULK_MESSAGES, chunkMessages } from './chunk';

function turns(count: number): MessageCreate[] {
  return Array.from({ length: count }, (_, index) => ({
    content: `turn ${index + 1}`,
    speaker: 'SUBJECT' as const,
    sent_at: null,
  }));
}

describe('chunkMessages', () => {
  it('returns nothing for an empty transcript', () => {
    expect(chunkMessages([])).toEqual([]);
  });

  it('keeps a transcript that fits in one request as one request', () => {
    expect(chunkMessages(turns(MAX_BULK_MESSAGES))).toHaveLength(1);
  });

  it('splits at the API cap', () => {
    const chunks = chunkMessages(turns(MAX_BULK_MESSAGES + 1));
    expect(chunks).toHaveLength(2);
    expect(chunks[0]).toHaveLength(MAX_BULK_MESSAGES);
    expect(chunks[1]).toHaveLength(1);
  });

  it('preserves order across the split, which is what sequence numbers depend on', () => {
    const flattened = chunkMessages(turns(1_100)).flat();
    expect(flattened.map((message) => message.content)).toEqual(
      turns(1_100).map((message) => message.content),
    );
  });

  it('never exceeds the API cap, whatever size it is asked for', () => {
    for (const chunk of chunkMessages(turns(900), 10_000)) {
      expect(chunk.length).toBeLessThanOrEqual(MAX_BULK_MESSAGES);
    }
  });

  it('treats a nonsensical size as one message per request rather than looping forever', () => {
    expect(chunkMessages(turns(3), 0)).toHaveLength(3);
    expect(chunkMessages(turns(3), -5)).toHaveLength(3);
  });
});
