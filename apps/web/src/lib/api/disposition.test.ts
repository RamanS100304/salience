import { describe, expect, it } from 'vitest';

import { filenameFromDisposition } from './disposition';

describe('filenameFromDisposition', () => {
  it('reads the header the reports API sends', () => {
    expect(
      filenameFromDisposition(
        `attachment; filename="salience-person-demo-b.pdf"; filename*=UTF-8''salience-person-demo-b.pdf`,
      ),
    ).toBe('salience-person-demo-b.pdf');
  });

  it('prefers the UTF-8 name, as a browser does', () => {
    expect(
      filenameFromDisposition(
        `attachment; filename="r.pdf"; filename*=UTF-8''r%C3%A9sum%C3%A9.pdf`,
      ),
    ).toBe('résumé.pdf');
  });

  it('falls back to the plain name when the UTF-8 one is malformed or absent', () => {
    expect(filenameFromDisposition(`attachment; filename*=UTF-8''%E0%A4; filename="a.pdf"`)).toBe(
      'a.pdf',
    );
    expect(filenameFromDisposition('attachment; filename=plain.pdf')).toBe('plain.pdf');
  });

  it('answers null when there is no name', () => {
    expect(filenameFromDisposition(null)).toBeNull();
    expect(filenameFromDisposition('attachment')).toBeNull();
    expect(filenameFromDisposition('attachment; filename=""')).toBeNull();
  });
});
