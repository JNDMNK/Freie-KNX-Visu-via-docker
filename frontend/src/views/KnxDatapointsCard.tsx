import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type KnxDatapoint, type KnxDatapointInput } from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { useTask } from '../task';
import { DatapointList } from './DatapointList';

// The common types first; every other supported type can be typed in.
const COMMON_DPTS = [
  '1.001',
  '1.008',
  '1.017',
  '1.019',
  '5.001',
  '9.001',
  '9.004',
  '9.005',
  '9.007',
  '13.010',
  '14.056',
  '16.000',
];

const EMPTY: KnxDatapointInput = {
  name: '',
  address: '',
  dpt: '1.001',
  readable: true,
  writable: false,
};

export function KnxDatapointsCard({ version }: { version: number }) {
  const { t } = useTranslation();
  const { drivers, datapoints } = useLive();
  const [stored, setStored] = useState<KnxDatapoint[]>([]);
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [form, setForm] = useState<KnxDatapointInput>(EMPTY);
  const { busy, error, run } = useTask();
  const driver = drivers.find((candidate) => candidate.type === 'knx');

  const load = useCallback(async () => setStored(await api.knxDatapoints()), []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reload after the connection was saved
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
      {stored.length === 0 && <p className="hint">{t('datapoints.empty')}</p>}
      <DatapointList
        datapoints={datapoints.filter((point) => point.driver_id === driver?.id)}
        details={(id) => {
          const point = stored.find((candidate) => candidate.id === id);
          return (
            point && (
              <button type="button" className="quiet" onClick={() => edit(point)}>
                {point.address} · {point.dpt}
              </button>
            )
          );
        }}
      />
      {!driver && stored.length > 0 && <p className="hint">{t('datapoints.notConnected')}</p>}
    </section>
  );
}
