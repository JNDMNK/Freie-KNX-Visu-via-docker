import { expect, test } from 'vitest';
import { type Action, edit, newEditor, newSymbol, pasted } from './editor';

const start = () =>
  newEditor([
    newSymbol({ device_id: 1 }, { x: 0.2, y: 0.5 }),
    newSymbol({ device_id: 2 }, { x: 0.9, y: 0.5 }),
  ]);
const ids = (state: ReturnType<typeof start>) => state.symbols.map((item) => item.id);
const run = (state: ReturnType<typeof start>, ...actions: Action[]) => actions.reduce(edit, state);

test('moves several symbols together and keeps them on the plan', () => {
  const state = start();
  const moved = run(
    state,
    { type: 'select', ids: ids(state) },
    { type: 'move', dx: 0.5, dy: -0.1 },
  );
  const [first, second] = moved.symbols;
  expect(first?.x).toBeCloseTo(0.3); // the second one has reached the edge
  expect(second?.x).toBeCloseTo(1);
  expect(first?.y).toBeCloseTo(0.4);
});

test('undoes and repeats, and one slider movement is one step', () => {
  const state = start();
  const changed = run(
    state,
    { type: 'select', ids: ids(state).slice(0, 1) },
    { type: 'change', patch: { size: 0.1 }, group: 'size' },
    { type: 'change', patch: { size: 0.2 }, group: 'size' },
    { type: 'change', patch: { rotation: 90 }, group: 'rotation' },
  );
  const undone = run(changed, { type: 'undo' }, { type: 'undo' });
  expect(undone.symbols).toBe(state.symbols);
  expect(undone.past).toHaveLength(0);
  const again = run(undone, { type: 'redo' }, { type: 'redo' });
  expect(again.symbols[0]).toMatchObject({ size: 0.2, rotation: 90 });
  expect(again.symbols[1]?.size).toBe(0.05);
  // A new change ends what could be repeated.
  expect(run(undone, { type: 'remove' }).future).toHaveLength(0);
});

test('copies get their own identity', () => {
  const state = start();
  const copies = pasted(state.symbols);
  const added = run(state, { type: 'add', symbols: copies });
  expect(new Set(ids(added)).size).toBe(4);
  expect(added.selected).toEqual(copies.map((item) => item.id));
  expect(run(added, { type: 'remove' }).symbols).toEqual(state.symbols);
  expect(copies.every((item) => item.x <= 1)).toBe(true);
});
