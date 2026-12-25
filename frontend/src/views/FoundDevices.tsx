import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type ChosenDevice, type DeviceSetup, type FoundDevice } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { SpaceOptions } from './RoomsCard';

interface Row extends FoundDevice {
  chosen: boolean;
  space_id: number | null;
}

/** The room that a device names itself. */
const roomOf = (area: string | null, { spaces }: DeviceSetup) =>
  spaces.find((space) => space.name.toLowerCase() === area?.toLowerCase())?.id ?? null;

/** The devices another system offers, to take over some of them. */
export function FoundDevices({
  texts,
  search,
  take,
}: {
  texts: 'mqttSearch' | 'homeAssistantSearch' | 'modbusSearch';
  search: () => Promise<FoundDevice[]>;
  take: (chosen: ChosenDevice[]) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [setup, setSetup] = useState<DeviceSetup | null>(null);
  const [found, setFound] = useState(0);
  const [rows, setRows] = useState<Row[]>([]);
  const [filter, setFilter] = useState('');
  const [made, setMade] = useState(0);
  const { busy, error, run } = useTask();
  const title = useId();
  const chosen = rows.filter((row) => row.chosen && row.name.trim());
  const shown = rows.filter((row) =>
    `${row.name} ${row.area ?? ''} ${t(`kind.${row.kind}`)}`
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  const change = (keys: string[], changes: Partial<Row>) =>
    setRows((all) => all.map((row) => (keys.includes(row.key) ? { ...row, ...changes } : row)));

  async function start() {
    const [devices, rooms] = await Promise.all([search(), api.deviceSetup()]);
    setSetup(rooms);
    setFound(devices.length);
    setFilter('');
    setRows(
      devices
        .filter((device) => !device.known)
        .map((device) => ({ ...device, chosen: false, space_id: roomOf(device.area, rooms) })),
    );
  }

  async function finish() {
    await take(chosen.map(({ key, name, space_id }) => ({ key, name, space_id })));
    setMade(chosen.length);
    setRows((all) => all.filter((row) => !chosen.includes(row)));
  }

  return (
    <section className="card wide" aria-labelledby={title}>
      <h2 id={title}>{t(`${texts}.title`)}</h2>
      <p>{t(`${texts}.intro`)}</p>
      <div className="actions">
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setMade(0);
            void run(start);
          }}
        >
          {t(busy ? 'knx.working' : `${texts}.start`)}
        </button>
      </div>
      <ErrorText error={error} />
      {made > 0 && <p role="status">✓ {t('found.made', { count: made })}</p>}
      {setup && rows.length === 0 && made === 0 && (
        <p className="hint">{t(found > 0 ? 'found.allKnown' : `${texts}.none`)}</p>
      )}
      {setup && rows.length > 0 && (
        <>
          {rows.length > 10 && (
            <input
              type="search"
              aria-label={t('found.filter')}
              placeholder={t('found.filter')}
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
            />
          )}
          <label className="switch">
            <input
              type="checkbox"
              checked={shown.length > 0 && shown.every((row) => row.chosen)}
              onChange={(event) =>
                change(
                  shown.map((row) => row.key),
                  { chosen: event.target.checked },
                )
              }
            />
            {t('suggestions.all')}
          </label>
          <ul className="datapoints suggestions">
            {shown.map((row) => (
              <li key={row.key}>
                <input
                  type="checkbox"
                  aria-label={t('suggestions.take', { name: row.name })}
                  checked={row.chosen}
                  onChange={(event) => change([row.key], { chosen: event.target.checked })}
                />
                <div>
                  <input
                    aria-label={t('devices.name')}
                    maxLength={200}
                    value={row.name}
                    onChange={(event) => change([row.key], { name: event.target.value })}
                  />
                  <span className="hint">
                    {t(`kind.${row.kind}`)}: {row.slots.map((slot) => t(`slot.${slot}`)).join(', ')}
                    {row.area && row.space_id === null && ` (${row.area})`}
                  </span>
                </div>
                <select
                  aria-label={t('devices.room')}
                  value={row.space_id ?? ''}
                  onChange={(event) =>
                    change([row.key], { space_id: Number(event.target.value) || null })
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
              onClick={() => void run(finish)}
            >
              {t('suggestions.apply', { count: chosen.length })}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
