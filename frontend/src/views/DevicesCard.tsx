import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Device, type DeviceInput, type DeviceSetup } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { DeviceForm, EMPTY_DEVICE } from './DeviceForm';
import { MoveButtons, SpaceOptions } from './RoomsCard';

interface Props {
  setup: DeviceSetup;
  reload: () => Promise<void>;
}

export function DevicesCard({ setup, reload }: Props) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [form, setForm] = useState<DeviceInput>(EMPTY_DEVICE);
  const [room, setRoom] = useState<string>('all');
  const { busy, error, run } = useTask();

  function change(work: () => Promise<unknown>) {
    void run(async () => {
      await work();
      setEditing(null);
      await reload();
    });
  }

  function edit(device: Device) {
    const { id, category, ...input } = device;
    setForm(input);
    setEditing(id);
  }

  const devices = setup.devices.filter(
    (device) => room === 'all' || String(device.space_id ?? '') === room,
  );
  return (
    <section className="card" aria-labelledby="devices-title">
      <h2 id="devices-title">{t('devices.title')}</h2>
      {editing === null ? (
        <div className="actions">
          <button
            type="button"
            onClick={() => {
              setForm({ ...EMPTY_DEVICE, space_id: Number(room) || null });
              setEditing('new');
            }}
          >
            {t('devices.add')}
          </button>
        </div>
      ) : (
        <DeviceForm
          key={editing}
          setup={setup}
          initial={form}
          busy={busy}
          onSave={(input) =>
            change(() =>
              typeof editing === 'number'
                ? api.changeDevice(editing, input)
                : api.addDevices([input]),
            )
          }
          onCancel={() => setEditing(null)}
          onDelete={
            typeof editing === 'number' ? () => change(() => api.deleteDevice(editing)) : undefined
          }
        />
      )}
      <ErrorText error={error} />
      <label>
        {t('devices.filter')}
        <select value={room} onChange={(event) => setRoom(event.target.value)}>
          <option value="all">{t('devices.all')}</option>
          <SpaceOptions spaces={setup.spaces} none={t('home.noRoom')} />
        </select>
      </label>
      {devices.length === 0 && <p className="hint">{t('devices.empty')}</p>}
      <ul className="datapoints">
        {devices.map((device) => (
          <li key={device.id}>
            <button type="button" className="quiet name" onClick={() => edit(device)}>
              {device.name}
              <span className="hint">
                {t(`kind.${device.kind}`)}
                {device.hidden && ` (${t('rooms.isHidden')})`}
              </span>
            </button>
            <MoveButtons
              items={devices}
              item={device}
              onMove={(ids) => change(() => api.orderDevices(ids))}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
