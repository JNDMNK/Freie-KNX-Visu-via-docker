import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type DeviceSetup, type Suggestion } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { SpaceOptions } from './RoomsCard';

interface Row extends Suggestion {
  key: number;
  chosen: boolean;
}

export function SuggestionsCard({
  setup,
  reload,
}: {
  setup: DeviceSetup;
  reload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<Row[] | null>(null);
  const { busy, error, run } = useTask();
  const addresses = new Map(setup.datapoints.map((point) => [point.id, point.address]));
  const chosen = rows?.filter((row) => row.chosen && row.name.trim()) ?? [];

  const load = async () =>
    setRows((await api.suggestions()).map((item, key) => ({ ...item, key, chosen: true })));

  const change = (key: number, changes: Partial<Row>) =>
    setRows((all) => all?.map((row) => (row.key === key ? { ...row, ...changes } : row)) ?? null);

  return (
    <section className="card wide" aria-labelledby="suggestions-title">
      <h2 id="suggestions-title">{t('suggestions.title')}</h2>
      <p>{t('suggestions.intro')}</p>
      <div className="actions">
        <button type="button" disabled={busy} onClick={() => void run(load)}>
          {t('suggestions.load')}
        </button>
      </div>
      <ErrorText error={error} />
      {rows?.length === 0 && <p className="hint">{t('suggestions.none')}</p>}
      {rows && rows.length > 0 && (
        <>
          <label className="switch">
            <input
              type="checkbox"
              checked={rows.every((row) => row.chosen)}
              onChange={(event) =>
                setRows(rows.map((row) => ({ ...row, chosen: event.target.checked })))
              }
            />
            {t('suggestions.all')}
          </label>
          <ul className="datapoints suggestions">
            {rows.map((row) => (
              <li key={row.key}>
                <input
                  type="checkbox"
                  aria-label={t('suggestions.take', { name: row.name })}
                  checked={row.chosen}
                  onChange={(event) => change(row.key, { chosen: event.target.checked })}
                />
                <div>
                  <input
                    aria-label={t('devices.name')}
                    maxLength={200}
                    value={row.name}
                    onChange={(event) => change(row.key, { name: event.target.value })}
                  />
                  <span className="hint">
                    {t(`kind.${row.kind}`)}:{' '}
                    {Object.entries(row.slots)
                      .map(([slot, id]) => `${t(`slot.${slot}`)} ${addresses.get(id)}`)
                      .join(', ')}
                  </span>
                </div>
                <select
                  aria-label={t('devices.room')}
                  value={row.space_id ?? ''}
                  onChange={(event) =>
                    change(row.key, { space_id: Number(event.target.value) || null })
                  }
                >
                  <SpaceOptions spaces={setup.spaces} none={t('home.noRoom')} />
                </select>
              </li>
            ))}
          </ul>
          <div className="actions">
            <button
              type="button"
              disabled={busy || chosen.length === 0}
              onClick={() =>
                void run(async () => {
                  await api.addDevices(
                    chosen.map(({ key, chosen: _, ...item }) => ({
                      ...item,
                      favorite: false,
                      hidden: false,
                      confirm: false,
                      inverted: false,
                      number: null,
                    })),
                  );
                  await reload();
                  await load();
                })
              }
            >
              {t('suggestions.apply', { count: chosen.length })}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
