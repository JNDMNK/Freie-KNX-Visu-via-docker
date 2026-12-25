import i18next from 'i18next';
import type { Curve, CurveMoment, Span } from './api';
import { formatDay, formatNumber } from './i18n';

/** What a diagram can show: something was measured at that time. */
export type Known = CurveMoment & { value: number };
const isKnown = (moment: CurveMoment): moment is Known => moment.value !== null;

/** The same day, a week or a year further on or back. `day` is like 2026-12-25. */
export function shiftDay(day: string, span: Span, by: 1 | -1): string {
  const date = new Date(`${day}T00:00:00Z`);
  if (span === 'year') date.setUTCFullYear(date.getUTCFullYear() + by, 0, 1);
  else date.setUTCDate(date.getUTCDate() + by * (span === 'week' ? 7 : 1));
  return date.toISOString().slice(0, 10);
}

/** Round numbers from below the lowest to above the highest value. */
export function scale(low: number, high: number): number[] {
  const range = high - low || Math.max(Math.abs(high) * 0.1, 1);
  const rough = range / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = power * ([1, 2, 5].find((factor) => factor * power >= rough) ?? 10);
  const first = Math.floor(low / step);
  let last = Math.ceil(high / step);
  if (last === first) last += 1;
  return Array.from({ length: last - first + 1 }, (_, n) =>
    Number(((first + n) * step).toPrecision(12)),
  );
}

/** A line stops where nothing was recorded, instead of guessing the way. */
export function pieces(moments: CurveMoment[], minutes: number): Known[][] {
  const found: Known[][] = [];
  let before = Number.NEGATIVE_INFINITY;
  for (const moment of moments.filter(isKnown)) {
    const at = Date.parse(moment.at);
    // Half a step more, as a day has 25 hours when the clocks change.
    if (at - before > minutes * 1.5 * 60_000) found.push([]);
    found.at(-1)?.push(moment);
    before = at;
  }
  return found;
}

const amount = (value: number, unit: string | null) =>
  `${formatNumber(value, Math.abs(value) < 10 ? 2 : 1)} ${unit ?? ''}`.trim();

export const valueText = (curve: Curve, value: number) =>
  curve.counted ? amount(value, curve.unit) : `${formatNumber(value)} ${curve.unit ?? ''}`.trim();

/** The time a moment stands for. */
export function momentText(curve: Curve, span: Span, at: string): string {
  if (span === 'day') return formatDay(at, { hour: '2-digit', minute: '2-digit' });
  if (span === 'year' && curve.counted) return formatDay(at, { month: 'long' });
  if (curve.step >= 24 * 60)
    return formatDay(at, { weekday: 'short', day: 'numeric', month: 'short' });
  return formatDay(at, { weekday: 'short', hour: '2-digit', minute: '2-digit' });
}

/** The day, week or year that is shown. */
export function periodText(curve: Curve, span: Span): string {
  if (span === 'year') return formatDay(curve.start, { year: 'numeric' });
  if (span === 'day') return formatDay(curve.start, { dateStyle: 'full' });
  const last = new Date(Date.parse(curve.end) - 1).toISOString();
  return i18next.t('history.weekRange', {
    first: formatDay(curve.start, { day: 'numeric', month: 'short' }),
    last: formatDay(last, { day: 'numeric', month: 'short', year: 'numeric' }),
  });
}

/** One line about everything that is shown. */
export function summaryText(curve: Curve): string {
  const known = curve.moments.filter(isKnown);
  if (known.length === 0) return i18next.t('history.empty');
  const sum = known.reduce((total, moment) => total + moment.value, 0);
  if (curve.counted) return i18next.t('history.total', { value: valueText(curve, sum) });
  return i18next.t('history.range', {
    low: valueText(curve, Math.min(...known.map((moment) => moment.low ?? moment.value))),
    high: valueText(curve, Math.max(...known.map((moment) => moment.high ?? moment.value))),
    average: valueText(curve, sum / known.length),
  });
}
