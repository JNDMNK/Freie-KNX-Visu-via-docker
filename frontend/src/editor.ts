import type { PlanSymbol } from './api';

export interface Editor {
  symbols: PlanSymbol[];
  selected: string[];
  past: PlanSymbol[][];
  future: PlanSymbol[][];
  /** Names the last change, so dragging a slider becomes one step to undo. */
  group: string | null;
}

export type Action =
  | { type: 'load'; symbols: PlanSymbol[] }
  | { type: 'select'; ids: string[] }
  | { type: 'toggle'; id: string }
  | { type: 'change'; patch: Partial<PlanSymbol>; group: string }
  | { type: 'move'; dx: number; dy: number; group?: string }
  | { type: 'add'; symbols: PlanSymbol[] }
  | { type: 'remove' }
  | { type: 'undo' }
  | { type: 'redo' };

const HISTORY = 100;
const inside = (value: number) => Math.min(1, Math.max(0, value));

export const newEditor = (symbols: PlanSymbol[]): Editor => ({
  symbols,
  selected: [],
  past: [],
  future: [],
  group: null,
});

/** How far the chosen symbols can go, so that all of them stay on the plan and keep their form. */
export function limitMove(symbols: PlanSymbol[], dx: number, dy: number): [number, number] {
  const limit = (delta: number, places: number[]) =>
    Math.min(1 - Math.max(...places), Math.max(-Math.min(...places), delta));
  if (symbols.length === 0) return [0, 0];
  return [
    limit(
      dx,
      symbols.map((item) => item.x),
    ),
    limit(
      dy,
      symbols.map((item) => item.y),
    ),
  ];
}

export function edit(state: Editor, action: Action): Editor {
  const isSelected = (item: PlanSymbol) => state.selected.includes(item.id);
  const commit = (symbols: PlanSymbol[], group: string | null = null): Editor => ({
    ...state,
    symbols,
    past:
      group !== null && group === state.group
        ? state.past
        : [...state.past.slice(-HISTORY + 1), state.symbols],
    future: [],
    group,
  });
  const existing = (symbols: PlanSymbol[]) =>
    state.selected.filter((id) => symbols.some((item) => item.id === id));

  switch (action.type) {
    case 'load':
      return newEditor(action.symbols);
    case 'select':
      return { ...state, selected: action.ids, group: null };
    case 'toggle':
      return {
        ...state,
        group: null,
        selected: state.selected.includes(action.id)
          ? state.selected.filter((id) => id !== action.id)
          : [...state.selected, action.id],
      };
    case 'change':
      return commit(
        state.symbols.map((item) => (isSelected(item) ? { ...item, ...action.patch } : item)),
        action.group,
      );
    case 'move': {
      const [dx, dy] = limitMove(state.symbols.filter(isSelected), action.dx, action.dy);
      if (dx === 0 && dy === 0) return state;
      return commit(
        state.symbols.map((item) =>
          isSelected(item) ? { ...item, x: inside(item.x + dx), y: inside(item.y + dy) } : item,
        ),
        action.group,
      );
    }
    case 'add':
      return {
        ...commit([...state.symbols, ...action.symbols]),
        selected: action.symbols.map((item) => item.id),
      };
    case 'remove':
      if (state.selected.length === 0) return state;
      return { ...commit(state.symbols.filter((item) => !isSelected(item))), selected: [] };
    case 'undo': {
      const symbols = state.past.at(-1);
      if (!symbols) return state;
      return {
        symbols,
        selected: existing(symbols),
        past: state.past.slice(0, -1),
        future: [state.symbols, ...state.future],
        group: null,
      };
    }
    case 'redo': {
      const [symbols, ...future] = state.future;
      if (!symbols) return state;
      return {
        symbols,
        selected: existing(symbols),
        past: [...state.past, state.symbols],
        future,
        group: null,
      };
    }
  }
}

const newId = () =>
  // crypto.randomUUID needs HTTPS, and the app also runs over plain HTTP at home.
  Array.from(crypto.getRandomValues(new Uint8Array(9)), (byte) => byte.toString(36)).join('');

type Target = Partial<Pick<PlanSymbol, 'device_id' | 'plan_id' | 'space_id'>>;

export function newSymbol(target: Target, place: { x: number; y: number }): PlanSymbol {
  return {
    id: newId(),
    device_id: null,
    plan_id: null,
    space_id: null,
    ...target,
    ...place,
    size: 0.05,
    rotation: 0,
    icon: null,
    label: target.device_id ? 'status' : 'name',
    text: '',
    color_on: null,
    color_off: null,
  };
}

/** Pasted symbols lie a little beside the copied ones. */
export const pasted = (symbols: PlanSymbol[]): PlanSymbol[] =>
  symbols.map((item) => ({
    ...item,
    id: newId(),
    x: inside(item.x + 0.03),
    y: inside(item.y + 0.03),
  }));
