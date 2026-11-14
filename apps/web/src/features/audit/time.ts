/**
 * An instant's local parts, assembled here rather than by a date style: the
 * server's and the browser's ICU may join a styled date with different words
 * ("at" or a comma), and the text must be the same on both, or React has to
 * redraw it (a hydration mismatch).
 */
function parts(iso: string, timeZone: string) {
  const values = new Map(
    new Intl.DateTimeFormat('en-GB', {
      timeZone,
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(new Date(iso))
      .map((part) => [part.type, part.value]),
  );
  const month = new Intl.DateTimeFormat('en-CA', { timeZone, month: '2-digit' }).format(
    new Date(iso),
  );
  return {
    weekday: values.get('weekday') ?? '',
    day: values.get('day') ?? '',
    month: values.get('month') ?? '',
    monthNumber: month,
    year: values.get('year') ?? '',
    hour: values.get('hour') ?? '',
    minute: values.get('minute') ?? '',
    second: values.get('second') ?? '',
  };
}

/** The local calendar day an instant falls on, as `YYYY-MM-DD`, for grouping. */
export function dayKey(iso: string, timeZone: string): string {
  const p = parts(iso, timeZone);
  return `${p.year}-${p.monthNumber}-${p.day.padStart(2, '0')}`;
}

/** "Friday 13 November 2026" */
export function dayHeading(iso: string, timeZone: string): string {
  const p = parts(iso, timeZone);
  return `${p.weekday} ${p.day} ${p.month} ${p.year}`;
}

/** "19:56" */
export function clock(iso: string, timeZone: string): string {
  const p = parts(iso, timeZone);
  return `${p.hour}:${p.minute}`;
}

/** "Friday 13 November 2026, 19:56:12" */
export function fullMoment(iso: string, timeZone: string): string {
  const p = parts(iso, timeZone);
  return `${p.weekday} ${p.day} ${p.month} ${p.year}, ${p.hour}:${p.minute}:${p.second}`;
}
