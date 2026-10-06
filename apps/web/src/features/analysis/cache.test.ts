import { describe, expect, it } from 'vitest';

import { loadedMessages } from '@/features/messages/cache';

import { withAnalysis, withNoteCount, withTags } from './cache';
import { T0, T1, T2, appliedTag, message, prediction, transcript } from './test-support';

const two = () =>
  transcript(
    [message({ id: 'm-1', sequence_no: 1 })],
    [message({ id: 'm-2', sequence_no: 2, note_count: 2, tags: [appliedTag()] })],
  );

describe('withAnalysis', () => {
  it('puts the prediction on its turn', () => {
    const next = withAnalysis(two(), prediction({ message_id: 'm-1' }));
    expect(loadedMessages(next)[0]?.analysis?.id).toBe('p-1');
  });

  it('lets a COMPLETED row replace its own PENDING row', () => {
    const pending = prediction({ status: 'PENDING', result: null, created_at: T1 });
    const data = withAnalysis(two(), pending);
    const done = prediction({ status: 'COMPLETED', created_at: T1 });
    expect(loadedMessages(withAnalysis(data, done))[0]?.analysis?.status).toBe('COMPLETED');
  });

  it('never replaces a newer attempt with an older one that arrived late', () => {
    const newer = prediction({ id: 'p-new', created_at: T2 });
    const older = prediction({ id: 'p-old', created_at: T1 });
    const data = withAnalysis(two(), newer);
    expect(loadedMessages(withAnalysis(data, older))[0]?.analysis?.id).toBe('p-new');
  });

  it('replaces an older attempt with a newer one', () => {
    const older = prediction({ id: 'p-old', created_at: T0 });
    const newer = prediction({ id: 'p-new', created_at: T2 });
    const data = withAnalysis(two(), older);
    expect(loadedMessages(withAnalysis(data, newer))[0]?.analysis?.id).toBe('p-new');
  });

  it('does nothing for a turn that is not loaded', () => {
    const data = two();
    expect(withAnalysis(data, prediction({ message_id: 'not-loaded' }))).toBe(data);
  });
});

describe('withTags', () => {
  it('replaces the turn’s tags with the full set the API returned', () => {
    const tags = [appliedTag({ id: 't-9', name: 'urgent' })];
    const next = withTags(two(), { message_id: 'm-2', tags });
    expect(loadedMessages(next)[1]?.tags).toEqual(tags);
  });

  it('can clear every tag', () => {
    expect(loadedMessages(withTags(two(), { message_id: 'm-2', tags: [] }))[1]?.tags).toEqual([]);
  });
});

describe('withNoteCount', () => {
  it('sets the count a fresh thread reports', () => {
    expect(loadedMessages(withNoteCount(two(), 'm-1', 4))[0]?.note_count).toBe(4);
  });

  it('is a no-op when the turn already agrees, and treats a missing count as zero', () => {
    const data = two();
    expect(withNoteCount(data, 'm-2', 2)).toBe(data);
    expect(withNoteCount(data, 'm-1', 0)).toBe(data);
  });

  it('passes an unknown turn through', () => {
    const data = two();
    expect(withNoteCount(data, 'not-loaded', 3)).toBe(data);
  });
});
