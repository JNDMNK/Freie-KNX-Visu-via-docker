import { expect, test } from 'vitest';
import type { Device } from './api';
import './i18n';
import { answerSlot, type Points, roomsOf, statusOf, summarize, toggle } from './home';
import type { Datapoint, Value } from './live';

function device(kind: string, slots: Record<string, number>, more: Partial<Device> = {}): Device {
  return {
    id: 1,
    kind,
    category: 'other',
    name: kind,
    space_id: 1,
    favorite: false,
    hidden: false,
    confirm: false,
    inverted: false,
    number: null,
    slots,
    ...more,
  };
}

function points(values: Record<number, Value | null>, state: Datapoint['state'] = 'current') {
  const result: Points = new Map();
  for (const [key, value] of Object.entries(values)) {
    const id = Number(key);
    result.set(id, {
      id,
      driver_id: 1,
      name: '',
      value_type: 'switch',
      unit: null,
      readable: true,
      writable: false,
      value,
      state: value === null ? 'unknown' : state,
      reported_at: null,
    });
  }
  return result;
}

const dimmer = device('light', {
  switch: 1,
  switch_status: 2,
  brightness: 3,
  brightness_status: 4,
});

test('describes what the bus reported', () => {
  const text = (item: Device, values: Record<number, Value | null>) =>
    statusOf(item, points(values), true).text;
  expect(text(dimmer, { 2: true, 4: 60 })).toBe('Ein, 60 %');
  expect(text(dimmer, { 2: false, 4: 0 })).toBe('Aus');
  expect(text(device('light', { brightness_status: 4 }), { 4: 20 })).toBe('Ein, 20 %');
  const blind = device('blind', { move: 1, position_status: 2 });
  expect(text(blind, { 2: 0 })).toBe('Offen');
  expect(text(blind, { 2: 30 })).toBe('30 % geschlossen');
  expect(text(device('window', { value: 1 }), { 1: true })).toBe('Offen');
  expect(text(device('window', { value: 1 }, { inverted: true }), { 1: true })).toBe('Geschlossen');
});

test('describes colors, heating and scenes', () => {
  const lamp = device('light', { color: 1, color_status: 2 });
  expect(statusOf(lamp, points({ 2: '#ff0000' }), true)).toMatchObject({
    text: 'Ein',
    active: true,
    color: '#ff0000',
  });
  expect(statusOf(lamp, points({ 2: '#000000' }), true)).toMatchObject({ active: false });
  const white = device('light', { color_temperature_status: 1 });
  expect(statusOf(white, points({ 1: 2700 }), true).text).toBe('2.700 K');

  const heating = device('heating', { value: 1, setpoint_status: 2, heating_status: 3 });
  const warm = points({ 1: 21.2, 2: 22, 3: 40 });
  expect(statusOf(heating, warm, true)).toMatchObject({
    text: '21,2 °C, Soll 22 °C',
    active: true,
  });
  expect(statusOf(heating, warm, false).state).toBe('stale');
  expect(toggle(heating, warm, true)).toBeNull();
  expect(summarize([heating], warm, true).temperatureText).toBe('21,2 °C');
  expect(summarize([heating], points({ 1: null, 2: 22 }), true).temperatures).toEqual([]);
  const mode = device('heating', { mode: 1, mode_status: 2 });
  expect(statusOf(mode, points({ 2: 'economy' }), true).text).toBe('Nacht');

  const scene = device('scene', { scene: 1 }, { category: 'scene', number: 7 });
  expect(statusOf(scene, new Map(), true)).toMatchObject({ state: 'ready', active: null });
  expect(toggle(scene, new Map(), true)).toEqual({ slot: 'scene', value: 7 });
  const off = device('button', { press: 1 }, { category: 'scene', inverted: true });
  expect(toggle(off, new Map(), true)).toEqual({ slot: 'press', value: false });
  expect(summarize([scene, off], new Map(), true).uncertain).toEqual([]);
});

test('never claims a state that is not certain', () => {
  const known = points({ 2: true, 4: 60 });
  const stale = points({ 2: true, 4: 60 }, 'stale');
  expect(statusOf(dimmer, known, false)).toEqual({
    state: 'stale',
    text: 'Veraltet, zuletzt Ein, 60 %',
    active: null,
  });
  expect(statusOf(dimmer, stale, true).active).toBeNull();
  expect(statusOf(dimmer, points({ 2: null, 4: null }), true).state).toBe('unknown');
  expect(statusOf(dimmer, new Map(), true).state).toBe('unknown'); // the driver is off
  expect(statusOf(device('light', { switch: 1 }), points({ 1: null }), true).state).toBe('none');
  // Without a certain status a tap cannot know what to send.
  expect(toggle(dimmer, stale, true)).toBeNull();
  expect(summarize([dimmer], stale, true)).toMatchObject({ lights: [], uncertain: [dimmer] });
});

test('a tap sends the opposite of the reported status', () => {
  expect(toggle(dimmer, points({ 2: true, 4: 60 }), true)).toEqual({
    slot: 'switch',
    value: false,
  });
  const blind = device('blind', { move: 1, position_status: 2 });
  expect(toggle(blind, points({ 2: 0 }), true)).toEqual({ slot: 'move', value: true });
  expect(toggle(device('window', { value: 1 }), points({ 1: true }), true)).toBeNull();
  expect(answerSlot(dimmer, 'switch')).toBe('switch_status');
  expect(answerSlot(device('light', { switch: 1 }), 'switch')).toBeUndefined();
});

test('summarizes a home', () => {
  const warm = device('temperature', { value: 5 });
  const cold = device('temperature', { value: 6 });
  const outside = device('temperature', { value: 7 }, { space_id: null });
  const state = points({ 2: true, 4: 60, 5: 22.5, 6: 19, 7: 4 });
  const summary = summarize([dimmer, warm, cold, outside], state, true);
  expect(summary.lights).toEqual([dimmer]);
  expect(summary.temperatureText).toBe('19 – 22,5 °C');
});

test('lists rooms with their place and devices without a room', () => {
  const space = (id: number, parent_id: number | null, kind: string, name: string) => ({
    id,
    parent_id,
    kind,
    name,
    hidden: false,
  });
  const rooms = roomsOf({
    spaces: [
      space(1, null, 'building', 'Haus'),
      space(2, 1, 'floor', 'EG'),
      space(3, 2, 'room', 'Bad'),
    ],
    devices: [device('light', {}, { space_id: 3 }), device('wind', {}, { space_id: null })],
  });
  expect(rooms.map(({ name, place, devices }) => [name, place, devices.length])).toEqual([
    ['Bad', 'Haus · EG', 1],
    ['Ohne Raum', '', 1],
  ]);
});
