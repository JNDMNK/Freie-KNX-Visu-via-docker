import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type DeviceSetup, type Space, type SpaceInput } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';

const KINDS = ['building', 'floor', 'room'];
const EMPTY: SpaceInput = { name: '', kind: 'room', parent_id: null, hidden: false };

/** Spaces with their depth, parents before children. */
export function tree(spaces: Space[]): { space: Space; depth: number }[] {
  const visit = (parent: number | null, depth: number): { space: Space; depth: number }[] =>
    spaces
      .filter((space) => space.parent_id === parent)
      .flatMap((space) => [{ space, depth }, ...visit(space.id, depth + 1)]);
  return visit(null, 0);
}

export function SpaceOptions({ spaces, none }: { spaces: Space[]; none: string }) {
  return (
    <>
      <option value="">{none}</option>
      {tree(spaces).map(({ space, depth }) => (
        <option key={space.id} value={space.id}>
          {'\u00a0\u00a0'.repeat(depth)}
          {space.name}
        </option>
      ))}
    </>
  );
}

export function RoomsCard({ setup, reload }: { setup: DeviceSetup; reload: () => Promise<void> }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [form, setForm] = useState<SpaceInput>(EMPTY);
  const { busy, error, run } = useTask();

  function change(work: () => Promise<unknown>) {
    void run(async () => {
      await work();
      setEditing(null);
      await reload();
    });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    change(() =>
      typeof editing === 'number' ? api.changeSpace(editing, form) : api.addSpace(form),
    );
  }

  const siblings = (space: Space) =>
    setup.spaces.filter((other) => other.parent_id === space.parent_id);

  return (
    <section className="card" aria-labelledby="rooms-title">
      <h2 id="rooms-title">{t('rooms.title')}</h2>
      <p>{t('rooms.intro')}</p>
      {editing === null ? (
        <div className="actions">
          <button
            type="button"
            onClick={() => {
              setForm(EMPTY);
              setEditing('new');
            }}
          >
            {t('rooms.add')}
          </button>
        </div>
      ) : (
        <form className="fields" onSubmit={submit}>
          <label>
            {t('rooms.name')}
            <input
              required
              maxLength={200}
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
            />
          </label>
          <label>
            {t('rooms.kind')}
            <select
              value={form.kind}
              onChange={(event) => setForm({ ...form, kind: event.target.value })}
            >
              {[...new Set([...KINDS, form.kind])].map((kind) => (
                <option key={kind} value={kind}>
                  {t(`rooms.kinds.${kind}`, { defaultValue: t('rooms.kinds.other') })}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('rooms.parent')}
            <select
              value={form.parent_id ?? ''}
              onChange={(event) =>
                setForm({ ...form, parent_id: Number(event.target.value) || null })
              }
            >
              <SpaceOptions
                spaces={setup.spaces.filter((space) => space.id !== editing)}
                none={t('rooms.top')}
              />
            </select>
          </label>
          <label className="switch">
            <input
              type="checkbox"
              checked={form.hidden}
              onChange={(event) => setForm({ ...form, hidden: event.target.checked })}
            />
            {t('rooms.hidden')}
          </label>
          <div className="actions">
            <button type="submit" disabled={busy}>
              {t('common.save')}
            </button>
            <button type="button" className="quiet" onClick={() => setEditing(null)}>
              {t('common.cancel')}
            </button>
            {typeof editing === 'number' && (
              <button
                type="button"
                className="quiet danger"
                disabled={busy}
                onClick={() => change(() => api.deleteSpace(editing))}
              >
                {t('common.delete')}
              </button>
            )}
          </div>
        </form>
      )}
      <ErrorText error={error} />
      <ul className="datapoints">
        {tree(setup.spaces).map(({ space, depth }) => (
          <li key={space.id} style={{ paddingInlineStart: `${depth * 1.25}rem` }}>
            <button
              type="button"
              className="quiet name"
              onClick={() => {
                const { name, kind, parent_id, hidden } = space;
                setForm({ name, kind, parent_id, hidden });
                setEditing(space.id);
              }}
            >
              {space.name}
              {space.hidden && ` (${t('rooms.isHidden')})`}
            </button>
            <MoveButtons
              items={siblings(space)}
              item={space}
              onMove={(ids) => change(() => api.orderSpaces(ids))}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

interface MoveProps {
  items: { id: number }[];
  item: { id: number; name: string };
  onMove: (ids: number[]) => void;
}

export function MoveButtons({ items, item, onMove }: MoveProps) {
  const { t } = useTranslation();
  const ids = items.map((other) => other.id);
  const index = ids.indexOf(item.id);
  function move(target: number) {
    ids.splice(index, 1);
    ids.splice(target, 0, item.id);
    onMove(ids);
  }
  return (
    <span className="moves">
      <button
        type="button"
        className="quiet"
        disabled={index <= 0}
        aria-label={t('rooms.up', { name: item.name })}
        onClick={() => move(index - 1)}
      >
        ↑
      </button>
      <button
        type="button"
        className="quiet"
        disabled={index === ids.length - 1}
        aria-label={t('rooms.down', { name: item.name })}
        onClick={() => move(index + 1)}
      >
        ↓
      </button>
    </span>
  );
}
