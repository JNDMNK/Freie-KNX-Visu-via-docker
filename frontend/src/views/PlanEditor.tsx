import {
  type KeyboardEvent,
  type PointerEvent,
  useCallback,
  useEffect,
  useReducer,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';
import {
  type AdminPlan,
  api,
  type Device,
  type DeviceInput,
  type DeviceSetup,
  type PlanSymbol,
} from '../api';
import { edit, limitMove, newEditor, newSymbol, pasted } from '../editor';
import { ErrorText } from '../errors';
import { statusOf } from '../home';
import { Icon } from '../icons';
import { useLive } from '../live';
import { useTask } from '../task';
import { DeviceForm, EMPTY_DEVICE } from './DeviceForm';
import { Dialog } from './Dialog';
import { PictureUpload } from './PictureUpload';
import { PlanStage, type StageHandle } from './PlanStage';
import { linkTarget, SymbolFace, symbolStyle } from './PlanSymbols';
import { ScreenPreview } from './ScreenPreview';
import { SymbolSettings } from './SymbolSettings';

const SAVE_MS = 600;
const GRID = 1 / 50; // of the width of the plan
const STEP = 1 / 400;
const DRAG_PX = 4;

let clipboard: PlanSymbol[] = []; // also from one plan to another

interface Props {
  plan: AdminPlan;
  plans: AdminPlan[];
  setup: DeviceSetup;
  reload: () => Promise<void>;
}

type Target = Parameters<typeof newSymbol>[0];
type Box = { left: number; top: number; right: number; bottom: number };

export function PlanEditor({ plan, plans, setup, reload }: Props) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const [state, dispatch] = useReducer(edit, plan.symbols, newEditor);
  const { status, canPublish, flush, setSaved } = useDraft(plan, state.symbols);
  const stage = useRef<StageHandle>(null);
  const [grid, setGrid] = useState(false);
  const [offset, setOffset] = useState<[number, number]>([0, 0]); // while dragging
  const [frame, setFrame] = useState<Box | null>(null);
  const [ghost, setGhost] = useState<{ name: string; x: number; y: number } | null>(null);
  const [search, setSearch] = useState('');
  const [dialog, setDialog] = useState<'device' | 'preview' | 'discard' | null>(null);
  const [panel, setPanel] = useState<'devices' | 'symbol'>('devices');
  const [copied, setCopied] = useState(clipboard.length > 0);
  const { busy, error, run } = useTask();

  const selected = state.symbols.filter((item) => state.selected.includes(item.id));
  const ratio = plan.width / plan.height;
  const placed = new Set(state.symbols.map((item) => item.device_id));
  const unplaced = setup.devices.filter(
    (device) =>
      !placed.has(device.id) &&
      `${device.name} ${roomName(device)}`.toLowerCase().includes(search.toLowerCase()),
  );

  function roomName(device: Device) {
    return setup.spaces.find((space) => space.id === device.space_id)?.name ?? '';
  }

  const snap = (place: { x: number; y: number }) =>
    grid
      ? {
          x: Math.min(1, Math.round(place.x / GRID) * GRID),
          y: Math.min(1, Math.round(place.y / (GRID * ratio)) * GRID * ratio),
        }
      : place;

  function add(target: Target, place?: { x: number; y: number }) {
    const at = snap(place ?? stage.current?.middle() ?? { x: 0.5, y: 0.5 });
    dispatch({ type: 'add', symbols: [newSymbol(target, at)] });
  }

  function clearSelection() {
    dispatch({ type: 'select', ids: [] });
    setPanel('devices');
  }

  function copy() {
    clipboard = selected;
    setCopied(selected.length > 0);
  }

  function paste() {
    if (clipboard.length === 0) return;
    clipboard = pasted(clipboard);
    dispatch({ type: 'add', symbols: clipboard });
  }

  function keys(event: KeyboardEvent) {
    if ((event.target as HTMLElement).closest('input, select, dialog')) return;
    const control = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    const step = grid ? GRID : STEP;
    const arrows: Record<string, [number, number]> = {
      arrowleft: [-step, 0],
      arrowright: [step, 0],
      arrowup: [0, -step * ratio],
      arrowdown: [0, step * ratio],
    };
    const arrow = arrows[key];
    if (arrow && selected.length > 0)
      dispatch({ type: 'move', dx: arrow[0], dy: arrow[1], group: 'keys' });
    else if (key === 'delete' || key === 'backspace') dispatch({ type: 'remove' });
    else if (key === 'escape') clearSelection();
    else if (control && key === 'z') dispatch({ type: event.shiftKey ? 'redo' : 'undo' });
    else if (control && key === 'y') dispatch({ type: 'redo' });
    else if (control && key === 'c') copy();
    else if (control && key === 'v') paste();
    else if (control && key === 'a')
      dispatch({ type: 'select', ids: state.symbols.map((item) => item.id) });
    else return;
    event.preventDefault();
  }

  /** Drags the chosen symbols; a press without moving only chooses. */
  function dragSymbol(event: PointerEvent, symbol: PlanSymbol) {
    if (event.button !== 0) return;
    event.stopPropagation();
    setPanel('symbol');
    if (event.shiftKey || event.ctrlKey || event.metaKey) {
      dispatch({ type: 'toggle', id: symbol.id });
      return;
    }
    const moving = state.selected.includes(symbol.id) ? selected : [symbol];
    if (moving !== selected) dispatch({ type: 'select', ids: [symbol.id] });
    const box = (event.currentTarget as HTMLElement).parentElement?.getBoundingClientRect();
    if (!box) return;
    const from = { x: event.clientX, y: event.clientY };
    let delta: [number, number] = [0, 0];
    follow(event, {
      move: (now) => {
        const to = snap({
          x: symbol.x + (now.clientX - from.x) / box.width,
          y: symbol.y + (now.clientY - from.y) / box.height,
        });
        delta = limitMove(moving, to.x - symbol.x, to.y - symbol.y);
        setOffset(delta);
      },
      end: (cancelled) => {
        setOffset([0, 0]);
        if (!cancelled) dispatch({ type: 'move', dx: delta[0], dy: delta[1] });
      },
    });
  }

  /** With Shift a frame chooses all symbols in it. Otherwise the plan moves. */
  function background(event: PointerEvent) {
    if (!event.shiftKey) {
      const from = { x: event.clientX, y: event.clientY };
      const up = (end: globalThis.PointerEvent) => {
        if (Math.hypot(end.clientX - from.x, end.clientY - from.y) < DRAG_PX) clearSelection();
      };
      window.addEventListener('pointerup', up, { once: true });
      return false;
    }
    const start = stage.current?.toPlan(event.clientX, event.clientY);
    if (!start) return true;
    let box: Box | null = null;
    follow(event, {
      move: (now) => {
        const end = stage.current?.toPlan(now.clientX, now.clientY);
        if (!end) return;
        box = {
          left: Math.min(start.x, end.x),
          right: Math.max(start.x, end.x),
          top: Math.min(start.y, end.y),
          bottom: Math.max(start.y, end.y),
        };
        setFrame(box);
      },
      end: () => {
        setFrame(null);
        if (!box) return;
        const { left, right, top, bottom } = box;
        const ids = state.symbols
          .filter(({ x, y }) => x >= left && x <= right && y >= top && y <= bottom)
          .map((item) => item.id);
        dispatch({ type: 'select', ids });
        setPanel('symbol');
      },
    });
    return true;
  }

  function dragDevice(event: PointerEvent, device: Device) {
    if (event.button !== 0) return;
    follow(event, {
      move: (now) => setGhost({ name: device.name, x: now.clientX, y: now.clientY }),
      end: (cancelled, now) => {
        setGhost(null);
        const place = stage.current?.toPlan(now.clientX, now.clientY);
        if (!cancelled && place) add({ device_id: device.id }, place);
      },
    });
  }

  function saveDevice(input: DeviceInput) {
    void run(async () => {
      const [device] = await api.addDevices([input]);
      await reload();
      setDialog(null);
      if (device) add({ device_id: device.id });
    });
  }

  const tool = (text: string, action: () => void, enabled = true) => (
    <button type="button" className="quiet" disabled={!enabled} onClick={action}>
      {text}
    </button>
  );

  return (
    <section className="editor wide" aria-label={plan.name} onKeyDown={keys}>
      <div className="editor-title">
        <a href="#/verwaltung/grundrisse">‹ {t('editor.back')}</a>
        <h2>{plan.name}</h2>
        <span className="hint" role="status">
          {t(`editor.${status}`)}
        </span>
        <div className="actions">
          <button
            type="button"
            className="quiet"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await flush();
                setDialog('preview');
              })
            }
          >
            {t('preview.title')}
          </button>
          <button
            type="button"
            disabled={busy || !canPublish}
            onClick={() =>
              void run(async () => {
                await flush();
                setSaved(await api.publishPlan(plan.id));
              })
            }
          >
            {t('editor.publish')}
          </button>
        </div>
      </div>
      <ErrorText error={error} />
      <div className="actions" role="toolbar" aria-label={t('editor.tools')}>
        {tool(t('editor.undo'), () => dispatch({ type: 'undo' }), state.past.length > 0)}
        {tool(t('editor.redo'), () => dispatch({ type: 'redo' }), state.future.length > 0)}
        {tool(t('editor.copy'), copy, selected.length > 0)}
        {tool(t('editor.paste'), paste, copied)}
        {tool(t('editor.remove'), () => dispatch({ type: 'remove' }), selected.length > 0)}
        <label className="switch">
          <input
            type="checkbox"
            checked={grid}
            onChange={(event) => setGrid(event.target.checked)}
          />
          {t('editor.grid')}
        </label>
        {plan.published && tool(t('editor.discard'), () => setDialog('discard'), canPublish)}
      </div>
      <div className="editor-body">
        <PlanStage plan={plan} ref={stage} onBackground={background}>
          {(planWidth) => (
            <>
              {grid && (
                <span
                  className="grid"
                  style={{ backgroundSize: `${GRID * planWidth}px ${GRID * planWidth}px` }}
                />
              )}
              {state.symbols.map((symbol) => {
                const device = setup.devices.find((item) => item.id === symbol.device_id);
                const target = device
                  ? { name: device.name, icon: device.kind }
                  : linkTarget(symbol, { plans, spaces: setup.spaces });
                if (!target) return null;
                const isSelected = state.selected.includes(symbol.id);
                const shown = isSelected
                  ? { ...symbol, x: symbol.x + offset[0], y: symbol.y + offset[1] }
                  : symbol;
                return (
                  <button
                    key={symbol.id}
                    type="button"
                    className={`symbol-place ${isSelected ? 'selected' : ''}`}
                    style={symbolStyle(shown, planWidth)}
                    aria-label={target.name}
                    aria-pressed={isSelected}
                    onPointerDown={(event) => dragSymbol(event, symbol)}
                    onClick={(event) => {
                      // A pointer has chosen it already, this is the keyboard.
                      if (event.detail !== 0) return;
                      dispatch({ type: 'toggle', id: symbol.id });
                      setPanel('symbol');
                    }}
                  >
                    <SymbolFace
                      symbol={symbol}
                      icon={target.icon}
                      name={target.name}
                      status={device && statusOf(device, points, online)}
                    />
                  </button>
                );
              })}
              {frame && (
                <span
                  className="frame"
                  style={{
                    left: `${frame.left * 100}%`,
                    top: `${frame.top * 100}%`,
                    width: `${(frame.right - frame.left) * 100}%`,
                    height: `${(frame.bottom - frame.top) * 100}%`,
                  }}
                />
              )}
            </>
          )}
        </PlanStage>
        <div className="editor-side">
          <div className="views">
            {(['devices', 'symbol'] as const).map((name) => (
              <button
                key={name}
                type="button"
                className="quiet"
                aria-pressed={panel === name}
                onClick={() => setPanel(name)}
              >
                {t(`editor.panel.${name}`)}
              </button>
            ))}
          </div>
          {panel === 'symbol' && (
            <section className="card" aria-label={t('editor.panel.symbol')}>
              {selected.length > 0 ? (
                <SymbolSettings
                  selected={selected}
                  onChange={(patch, group) => dispatch({ type: 'change', patch, group })}
                />
              ) : (
                <p className="hint">{t('editor.selectHint')}</p>
              )}
            </section>
          )}
          {panel === 'devices' && (
            <>
              <section className="card" aria-labelledby="unplaced-title">
                <h3 id="unplaced-title">{t('editor.unplaced')}</h3>
                <button type="button" className="quiet" onClick={() => setDialog('device')}>
                  + {t('editor.newDevice')}
                </button>
                <input
                  type="search"
                  aria-label={t('editor.search')}
                  placeholder={t('editor.search')}
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
                <p className="hint">
                  {t(unplaced.length === 0 && !search ? 'editor.allPlaced' : 'editor.drag')}
                </p>
                <ul className="unplaced">
                  {unplaced.map((device) => (
                    <li key={device.id}>
                      <button
                        type="button"
                        className="quiet"
                        onPointerDown={(event) => dragDevice(event, device)}
                        onClick={() => add({ device_id: device.id })}
                      >
                        <Icon name={device.kind} />
                        <span>
                          {device.name}
                          <span className="hint">{roomName(device)}</span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
                <label>
                  {t('editor.link')}
                  <select
                    value=""
                    onChange={(event) => {
                      const [kind, id] = event.target.value.split(':');
                      if (kind) add({ [kind]: Number(id) });
                    }}
                  >
                    <option value="">{t('editor.linkChoose')}</option>
                    <optgroup label={t('editor.linkPlans')}>
                      {plans
                        .filter((other) => other.id !== plan.id)
                        .map((other) => (
                          <option key={other.id} value={`plan_id:${other.id}`}>
                            {other.name}
                          </option>
                        ))}
                    </optgroup>
                    <optgroup label={t('editor.linkSpaces')}>
                      {setup.spaces.map((space) => (
                        <option key={space.id} value={`space_id:${space.id}`}>
                          {space.name}
                        </option>
                      ))}
                    </optgroup>
                  </select>
                </label>
              </section>
              <section className="card" aria-label={t('editor.picture')}>
                <PictureUpload
                  label={t('editor.picture')}
                  onPicture={async (picture) => {
                    await flush();
                    await api.changePlanPicture(plan.id, picture);
                    await reload();
                  }}
                />
                <p className="hint">{t('editor.pictureHint')}</p>
              </section>
            </>
          )}
        </div>
      </div>
      {ghost && (
        <span className="ghost" style={{ left: ghost.x, top: ghost.y }}>
          {ghost.name}
        </span>
      )}
      {dialog === 'device' && (
        <Dialog title={t('editor.newDevice')} onClose={() => setDialog(null)}>
          <DeviceForm
            setup={setup}
            initial={{ ...EMPTY_DEVICE, space_id: plan.space_id }}
            busy={busy}
            onSave={saveDevice}
            onCancel={() => setDialog(null)}
          />
          <ErrorText error={error} />
        </Dialog>
      )}
      {dialog === 'preview' && (
        <ScreenPreview
          page={`/vorschau/${plan.id}`}
          withPanels
          hint={t('editor.previewHint')}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === 'discard' && (
        <Dialog title={t('editor.discard')} onClose={() => setDialog(null)}>
          <p>{t('editor.discardAsk')}</p>
          <div className="actions">
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await flush();
                  const old = await api.discardPlanDraft(plan.id);
                  setSaved(old, old.symbols);
                  dispatch({ type: 'load', symbols: old.symbols });
                  setDialog(null);
                })
              }
            >
              {t('editor.discard')}
            </button>
            <button type="button" className="quiet" onClick={() => setDialog(null)}>
              {t('common.cancel')}
            </button>
          </div>
        </Dialog>
      )}
    </section>
  );
}

interface Follower {
  move: (event: globalThis.PointerEvent) => void;
  end: (cancelled: boolean, event: globalThis.PointerEvent) => void;
}

/** Follows one pointer until it goes up. A press without real movement is no drag. */
function follow(start: PointerEvent, { move, end }: Follower) {
  let isDrag = false;
  const cleanup = new AbortController();
  const options = { signal: cleanup.signal };
  const listen = (type: 'pointermove' | 'pointerup' | 'pointercancel') =>
    window.addEventListener(
      type,
      (event) => {
        if (event.pointerId !== start.pointerId) return;
        if (type === 'pointermove') {
          isDrag ||=
            Math.hypot(event.clientX - start.clientX, event.clientY - start.clientY) >= DRAG_PX;
          if (isDrag) move(event);
          return;
        }
        cleanup.abort();
        if (!isDrag) return;
        end(type === 'pointercancel', event);
        // The click after a drag must not count as a tap.
        const swallow = (click: MouseEvent) => {
          click.stopPropagation();
          click.preventDefault();
        };
        window.addEventListener('click', swallow, { capture: true, once: true });
        setTimeout(() => window.removeEventListener('click', swallow, { capture: true }));
      },
      options,
    );
  listen('pointermove');
  listen('pointerup');
  listen('pointercancel');
}

/** Saves the draft a moment after every change, and at once when it is needed or the page closes. */
function useDraft(plan: AdminPlan, symbols: PlanSymbol[]) {
  const [known, setKnown] = useState({ symbols, published: plan.published && !plan.changed });
  const [failed, setFailed] = useState(false);
  const latest = useRef({ symbols, saved: symbols });
  latest.current.symbols = symbols;
  const queue = useRef(Promise.resolve());

  const flush = useCallback(() => {
    // One after the other, so an older draft never overwrites a newer one.
    const work = queue.current.then(async () => {
      const current = latest.current.symbols;
      if (current === latest.current.saved) return;
      try {
        await api.savePlanDraft(plan.id, current);
        latest.current.saved = current;
        setKnown({ symbols: current, published: false });
        setFailed(false);
      } catch (error) {
        setFailed(true);
        throw error;
      }
    });
    queue.current = work.catch(() => {});
    return work;
  }, [plan.id]);

  useEffect(() => {
    if (symbols === latest.current.saved) return;
    const timer = setTimeout(() => flush().catch(() => {}), SAVE_MS);
    return () => clearTimeout(timer);
  }, [symbols, flush]);

  useEffect(
    () => () => {
      flush().catch(() => {});
    },
    [flush],
  );

  const isSaved = known.symbols === symbols;
  return {
    status: failed ? 'unsaved' : !isSaved ? 'saving' : known.published ? 'published' : 'saved',
    canPublish: !isSaved || !known.published,
    flush,
    /** After publishing or going back, users see the draft as it is. */
    setSaved: (result: AdminPlan, shown = latest.current.symbols) => {
      latest.current.saved = shown;
      setKnown({ symbols: shown, published: !result.changed });
    },
  } as const;
}
