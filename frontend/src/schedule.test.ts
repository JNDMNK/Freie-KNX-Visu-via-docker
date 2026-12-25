import { expect, test } from 'vitest';
import type { Device, DeviceSetup } from './api';
import './i18n';
import {
  choiceOf,
  choicesOf,
  clock,
  daysText,
  minuteOf,
  readPosition,
  sameKind,
  whenText,
} from './schedule';

const device = (id: number, kind: string, slots: Record<string, number>, more = {}) =>
  ({ id, kind, slots, category: 'other', number: null, inverted: false, ...more }) as Device;

const blind = device(1, 'blind', { move: 1, stop: 2, position: 3 });
const setup = {
  devices: [
    blind,
    device(2, 'blind', { move: 4 }),
    device(3, 'blind', { position: 5 }),
    device(4, 'light', { switch: 6 }),
  ],
  datapoints: [],
} as unknown as DeviceSetup;

test('a device offers what a schedule can tell it', () => {
  const choices = choicesOf(blind, setup);
  expect(choices.map((choice) => choice.text)).toEqual(['Ab', 'Auf', 'Position']);
  const find = (slot: string, value: number | boolean | string) =>
    choiceOf({ device_id: 1, slot, value }, choices)?.text;
  expect(find('move', false)).toBe('Auf');
  expect(find('position', 37)).toBe('Position');
  expect(find('switch', true)).toBeUndefined();
  const scene = choicesOf(device(9, 'scene', { scene: 1 }, { number: 5 }), setup);
  expect(choiceOf({ device_id: 9, slot: 'scene', value: 2 }, scene)?.value).toBe(5);
});

test('one command goes to all others of the same kind that can take it', () => {
  const actions = [{ device_id: 1, slot: 'move', value: true }];
  expect(sameKind(actions, setup)).toEqual([{ device_id: 2, slot: 'move', value: true }]);
});

test('says when it runs', () => {
  const input = {
    name: '',
    enabled: true,
    days: [0, 1, 2, 3, 4, 5, 6],
    start: 'sunset' as const,
    minute: 0,
    offset: -15,
    earliest: null,
    latest: 1290,
    actions: [],
  };
  expect(whenText(input)).toBe('täglich, 15 Minuten vor Sonnenuntergang, spätestens 21:30 Uhr');
  expect(whenText({ ...input, start: 'time', minute: 425 })).toBe('täglich, 07:05 Uhr');
  expect(daysText([0, 2])).toBe('Mo, Mi');
  expect(minuteOf(clock(425))).toBe(425);
  expect(minuteOf('')).toBeNull();
});

test('reads a position from a map', () => {
  const berlin = { latitude: 52.52, longitude: 13.405 };
  for (const text of ['52.52, 13.405', '52.52,13.405', '52,52; 13,405', ' 52.52° 13.405° ']) {
    expect(readPosition(text)).toEqual(berlin);
  }
  expect(readPosition('-33.8,151.2')).toEqual({ latitude: -33.8, longitude: 151.2 });
  for (const text of ['', 'Berlin', '52.52', '95, 13', '1, 2, 3']) {
    expect(readPosition(text)).toBeNull();
  }
});
