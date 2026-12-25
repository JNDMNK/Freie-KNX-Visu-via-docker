import { expect, test } from 'vitest';
import type { Curve } from './api';
import { momentText, periodText, pieces, scale, shiftDay, summaryText } from './curve';
import { setTimeZone } from './i18n';

setTimeZone('Europe/Berlin');

const moment = (at: string, value: number | null) => ({ at, value, low: value, high: value });
const curve = (more: Partial<Curve>): Curve => ({
  day: '2026-12-25',
  counted: false,
  unit: '°C',
  start: '2026-12-24T23:00:00Z',
  end: '2026-12-25T23:00:00Z',
  step: 10,
  moments: [],
  since: null,
  ...more,
});

test('goes to the day, week or year before and after', () => {
  expect(shiftDay('2026-12-31', 'day', 1)).toBe('2027-01-01');
  expect(shiftDay('2026-01-03', 'week', -1)).toBe('2025-12-27');
  expect(shiftDay('2024-02-29', 'year', -1)).toBe('2023-01-01');
});

test('the scale has round numbers around all values', () => {
  expect(scale(20.3, 22.1)).toEqual([20, 20.5, 21, 21.5, 22, 22.5]);
  expect(scale(0, 37)).toEqual([0, 10, 20, 30, 40]);
  expect(scale(-3, 4)).toEqual([-4, -2, 0, 2, 4]);
  const flat = scale(21, 21);
  expect(flat[0]).toBeLessThanOrEqual(21);
  expect(flat.at(-1)).toBeGreaterThan(21);
  expect(scale(0, 0).length).toBeGreaterThan(1);
});

test('the line has a gap where nothing was recorded', () => {
  const found = pieces(
    [
      moment('2026-12-25T10:00:00Z', 1),
      moment('2026-12-25T10:10:00Z', 2),
      moment('2026-12-25T10:30:00Z', 3),
    ],
    10,
  );
  expect(found.map((piece) => piece.map(({ value }) => value))).toEqual([[1, 2], [3]]);
});

test('says what is shown in the time of the house', () => {
  const day = curve({
    moments: [moment('2026-12-25T10:00:00Z', 20), moment('2026-12-25T10:10:00Z', 22)],
  });
  expect(periodText(day, 'day')).toBe('Freitag, 25. Dezember 2026');
  expect(momentText(day, 'day', '2026-12-25T10:00:00Z')).toBe('11:00');
  expect(summaryText(day)).toBe('Niedrigster 20 °C, höchster 22 °C, Durchschnitt 21 °C');
  expect(summaryText(curve({}))).toBe('Für diesen Zeitraum gibt es keine Werte.');
  const used = curve({
    counted: true,
    unit: 'kWh',
    moments: [moment('x', 0.25), moment('y', null)],
  });
  expect(summaryText(used)).toBe('Zusammen 0,25 kWh');
});
