import { expect, test } from 'vitest';
import type { Device, Home, Plan, Space } from './api';
import { allowed, screenFor, startPage } from './screen';
import { hasDevice, newView, setDevice, toggleSpace } from './view-content';

test('recognizes phones, tablets and computers', () => {
  expect(screenFor(390, 844, true)).toBe('phone');
  expect(screenFor(844, 390, true)).toBe('phone'); // turned
  expect(screenFor(820, 1180, true)).toBe('tablet');
  expect(screenFor(1366, 1024, true)).toBe('tablet');
  expect(screenFor(1440, 900, false)).toBe('pc');
  expect(screenFor(500, 900, false)).toBe('phone'); // a narrow window
});

const space = (id: number, parent_id: number | null = null) => ({ id, parent_id }) as Space;
const device = (id: number, space_id: number | null) => ({ id, space_id }) as Device;

function home(change: Partial<Home['settings']> = {}, plans = [1]): Home {
  return {
    view: 1,
    views: [],
    settings: { ...newView().settings, ...change },
    spaces: [space(5)],
    devices: [],
    plans: plans.map((id) => ({ id }) as Plan),
  };
}

test('opens with what the admin set, then with the last choice', () => {
  expect(startPage(home(), 'pc', null)).toBe('raeume');
  expect(startPage(home(), 'pc', 'karte')).toBe('karte');
  expect(startPage(home({ start: 'karte' }), 'pc', null)).toBe('karte');
  expect(startPage(home({ start: 'karte' }), 'pc', 'raeume')).toBe('raeume');

  const kitchen = { ...home().settings.tablet, start: 'raum/5' };
  expect(startPage(home({ tablet: kitchen }), 'tablet', 'karte')).toBe('raum/5');
  expect(startPage(home({ tablet: kitchen }), 'pc', 'karte')).toBe('karte');
  // The room or plan is gone, or the view does not offer it any more.
  const gone = { ...kitchen, start: 'raum/6' };
  expect(startPage(home({ tablet: gone }), 'tablet', null)).toBe('raeume');
  expect(startPage(home({ start: 'karte' }, []), 'pc', 'karte')).toBe('raeume');
  expect(startPage(allowed(home({ mode: 'map', tablet: kitchen })), 'tablet', 'raeume')).toBe(
    'karte',
  );
  expect(startPage(allowed(home({ mode: 'rooms', start: 'karte' })), 'pc', 'karte')).toBe('raeume');
});

test('a view keeps only the exceptions that matter', () => {
  const spaces = [space(1), space(2, 1)];
  const [inside, outside] = [device(1, 2), device(2, null)];
  const devices = [inside, outside];
  const has = (view = newView()) => devices.map((item) => hasDevice(view, spaces, item));

  let view = toggleSpace(newView(), spaces, devices, 1);
  expect(has(view)).toEqual([true, false]);
  view = setDevice(setDevice(view, spaces, inside, false), spaces, outside, true);
  expect(has(view)).toEqual([false, true]);
  expect(setDevice(view, spaces, inside, true).devices_left_out).toEqual([]);

  view = toggleSpace(view, spaces, devices, 1); // the room is not in the view any more
  expect([view.devices_left_out, view.devices_shown]).toEqual([[], [2]]);
});
