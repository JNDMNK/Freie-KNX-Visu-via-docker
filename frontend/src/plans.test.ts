import { expect, test } from 'vitest';
import type { Home, Plan, Space } from './api';
import { newSymbol } from './editor';
import { inkOn, keepInside, planFor, roomLink, zoomAt } from './plans';

const plan = { width: 1000, height: 500 };
const area = { width: 548, height: 548 }; // with a margin of 24 on each side

test('shows the whole plan in the middle and never less', () => {
  expect(keepInside({ scale: 0.1, x: -900, y: 0 }, plan, area)).toEqual({
    scale: 0.5,
    x: 24,
    y: 149,
  });
  const far = keepInside({ scale: 2, x: -9999, y: 9999 }, plan, area);
  expect(far).toEqual({ scale: 2, x: -1476, y: 24 });
});

test('zooming keeps the point under the finger', () => {
  const before = { scale: 1, x: -200, y: 0 };
  const after = zoomAt(before, 2, { x: 100, y: 250 }, plan, area);
  expect((100 - after.x) / after.scale).toBeCloseTo((100 - before.x) / before.scale);
  expect(after.scale).toBe(2);
});

const space = (id: number, parent_id: number | null, kind: string): Space => ({
  id,
  parent_id,
  kind,
  name: kind,
  hidden: false,
});
const spaces = [space(1, null, 'building'), space(2, 1, 'floor'), space(3, 2, 'room')];
const made = (id: number, space_id: number | null, device_id?: number): Plan => ({
  id,
  name: String(id),
  space_id,
  ...plan,
  image: '',
  symbols: device_id ? [newSymbol({ device_id }, { x: 0, y: 0 })] : [],
});

test('stays in the same room or on the same floor when the view changes', () => {
  const find = (plans: Plan[], id: number) => {
    const home: Pick<Home, 'spaces' | 'devices' | 'plans'> = {
      spaces: [...spaces, space(4, null, 'room')],
      devices: [
        {
          id: 7,
          kind: 'light',
          category: 'light',
          name: '',
          space_id: 4,
          favorite: false,
          hidden: false,
          confirm: false,
          inverted: false,
          number: null,
          slots: {},
        },
      ],
      plans,
    };
    return planFor(home, id)?.id;
  };
  expect(find([made(1, 2), made(2, 3)], 3)).toBe(2); // the plan of the room itself
  expect(find([made(1, 2)], 3)).toBe(1); // the floor above it
  expect(find([made(1, 3)], 2)).toBe(1); // a room inside
  expect(find([made(1, 2), made(2, null, 7)], 4)).toBe(2); // where its devices are
  expect(find([made(1, 2)], 4)).toBeUndefined();
  expect(roomLink(spaces, 3)).toBe('#/raum/3');
  expect(roomLink(spaces, 2)).toBe('#/raeume/2');
  expect(roomLink(spaces, null)).toBe('#/raeume');
});

test('writes readable on any color', () => {
  expect(inkOn('#ffcf5c')).toBe('#1b1f24');
  expect(inkOn('#1f5fae')).toBe('#ffffff');
});
