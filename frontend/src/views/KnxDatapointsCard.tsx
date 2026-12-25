import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type ImportAddress, type KnxDatapoint, type KnxDatapointInput } from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { useTask } from '../task';
import { Command, Status } from './DatapointList';

// The common types first; every other supported type can be typed in.
const COMMON_DPTS = [
  '1.001',
  '1.008',
  '1.017',
  '1.019',
  '5.001',
  '7.600',
  '9.001',
  '9.004',
  '9.005',
  '9.007',
  '13.010',
  '14.056',
  '16.000',
  '17.001',
  '18.001',
  '20.102',
  '232.600',
  '251.600',
];

const SHOWN = 50;

const EMPTY: KnxDatapointInput = {
  name: '',
  address: '',
  dpt: '1.001',
  readable: true,
  writable: false,
};

export function KnxDatapointsCard({ version }: { version: number }) {
  const { t } = useTranslation();
  const { datapoints } = useLive();
  const [open, setOpen] = useState<ImportAddress[]>([]);
  const [missing, setMissing] = useState<string[]>([]);
  const [filter, setFilter] = useState('');
  const [stored, setStored] = useState<KnxDatapoint[]>([]);
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [form, setForm] = useState<KnxDatapointInput>(EMPTY);
  const { busy, error, run } = useTask();

  const load = useCallback(async () => {
    const [points, status] = await Promise.all([api.knxDatapoints(), api.importStatus()]);
    setStored(points);
    setOpen(status.open);
    setMissing(status.missing.map((item) => item.address));
  }, []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reload after an import
  useEffect(() => {
    void run(load);
  }, [run, load, version]);

  function edit(point: KnxDatapoint) {
    const { id, ...input } = point;
    setForm(input);
    setEditing(id);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      if (editing === 'new') await api.addKnxDatapoint(form);
      else if (editing !== null) await api.changeKnxDatapoint(editing, form);
      setEditing(null);
      await load();
    });
  }

  function remove(id: number) {
    void run(async () => {
      await api.deleteKnxDatapoint(id);
      setEditing(null);
      await load();
    });
  }

  const words = filter.toLowerCase();
  const matches = stored.filter((point) =>
    `${point.name} ${point.address}`.toLowerCase().includes(words),
  );
  const live = new Map(datapoints.map((point) => [point.id, point]));

  const kind = form.writable ? (form.readable ? 'both' : 'command') : 'status';

  return (
    <section className="card wide" aria-labelledby="datapoints-title">
      <h2 id="datapoints-title">{t('datapoints.title')}</h2>
      <p>{t('datapoints.intro')}</p>
      {editing === null ? (
        <div className="actions">
          <button
            type="button"
            onClick={() => {
              setForm(EMPTY);
              setEditing('new');
            }}
          >
            {t('datapoints.add')}
          </button>
        </div>
      ) : (
        <form className="fields" onSubmit={submit}>
          <label>
            {t('datapoints.name')}
            <input
              required
              maxLength={200}
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
            />
          </label>
          <label>
            {t('datapoints.address')}
            <input
              required
              placeholder="1/0/1"
              value={form.address}
              onChange={(event) => setForm({ ...form, address: event.target.value })}
            />
          </label>
          <label>
            {t('datapoints.dpt')}
            <input
              required
              list="dpts"
              value={form.dpt}
              onChange={(event) => setForm({ ...form, dpt: event.target.value })}
            />
            <datalist id="dpts">
              {COMMON_DPTS.map((dpt) => (
                <option key={dpt} value={dpt}>
                  {t(`dpt.${dpt.replace('.', '_')}`)}
                </option>
              ))}
            </datalist>
          </label>
          <label>
            {t('datapoints.kind')}
            <select
              value={kind}
              onChange={(event) =>
                setForm({
                  ...form,
                  readable: event.target.value !== 'command',
                  writable: event.target.value !== 'status',
                })
              }
            >
              {['status', 'command', 'both'].map((value) => (
                <option key={value} value={value}>
                  {t(`datapoints.kinds.${value}`)}
                </option>
              ))}
            </select>
          </label>
          <div className="actions">
            <button type="submit" disabled={busy}>
              {t('datapoints.save')}
            </button>
            <button type="button" className="quiet" onClick={() => setEditing(null)}>
              {t('datapoints.cancel')}
            </button>
            {editing !== 'new' && (
              <button
                type="button"
                className="quiet danger"
                disabled={busy}
                onClick={() => remove(editing)}
              >
                {t('datapoints.delete')}
              </button>
            )}
          </div>
        </form>
      )}
      <ErrorText error={error} />
      {open.length > 0 && (
        <details>
          <summary>
            {t('datapoints.open')} ({open.length})
          </summary>
          <p>{t('datapoints.openHint')}</p>
          <ul>
            {open.slice(0, SHOWN).map(({ address, name, dpt }) => (
              <li key={address}>
                <button
                  type="button"
                  className="quiet"
                  onClick={() => {
                    setForm({ ...EMPTY, name: name || address, address, dpt: '' });
                    setEditing('new');
                  }}
                >
                  {[address, name, dpt].filter(Boolean).join(' · ')}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      {stored.length === 0 ? (
        <p className="hint">{t('datapoints.empty')}</p>
      ) : (
        <input
          type="search"
          aria-label={t('datapoints.filter')}
          placeholder={t('datapoints.filter')}
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
      )}
      <ul className="datapoints">
        {matches.slice(0, SHOWN).map((point) => {
          const current = live.get(point.id);
          return (
            <li key={point.id}>
              <div className="grow">
                <span id={`point-${point.id}`}>{point.name}</span>
                <button type="button" className="quiet address" onClick={() => edit(point)}>
                  {point.address} · {point.dpt}
                </button>
                {missing.includes(point.address) && (
                  <span className="uncertain">{t('datapoints.missing')}</span>
                )}
              </div>
              {current?.writable && <Command point={current} />}
              {current?.readable && <Status point={current} />}
            </li>
          );
        })}
      </ul>
      {matches.length > SHOWN && (
        <p className="hint">{t('common.more', { count: matches.length - SHOWN })}</p>
      )}
    </section>
  );
}
