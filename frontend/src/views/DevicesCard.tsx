import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Device, type DeviceInput, type DeviceSetup } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { MoveButtons, SpaceOptions } from './RoomsCard';

const EMPTY: DeviceInput = {
  kind: 'light',
  name: '',
  space_id: null,
  favorite: false,
  hidden: false,
  confirm: false,
  inverted: false,
  slots: {},
};
const CONTACTS = ['window', 'presence', 'alarm'];

interface Props {
  setup: DeviceSetup;
  reload: () => Promise<void>;
}

export function DevicesCard({ setup, reload }: Props) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [form, setForm] = useState<DeviceInput>(EMPTY);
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

  function submit(event: FormEvent) {
    event.preventDefault();
    change(() =>
      typeof editing === 'number' ? api.changeDevice(editing, form) : api.addDevices([form]),
    );
  }

  const devices = setup.devices.filter(
    (device) => room === 'all' || String(device.space_id ?? '') === room,
  );
  const flags = [
    'favorite',
    'hidden',
    ...(Object.values(setup.kinds[form.kind]?.slots ?? {}).some((slot) => slot.command)
      ? ['confirm']
      : []),
    ...(CONTACTS.includes(form.kind) ? ['inverted'] : []),
  ] as ('favorite' | 'hidden' | 'confirm' | 'inverted')[];

  return (
    <section className="card" aria-labelledby="devices-title">
      <h2 id="devices-title">{t('devices.title')}</h2>
      {editing === null ? (
        <div className="actions">
          <button
            type="button"
            onClick={() => {
              setForm({ ...EMPTY, space_id: Number(room) || null });
              setEditing('new');
            }}
          >
            {t('devices.add')}
          </button>
        </div>
      ) : (
        <form className="fields" onSubmit={submit}>
          <label>
            {t('devices.name')}
            <input
              required
              maxLength={200}
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
            />
          </label>
          <label>
            {t('devices.kind')}
            <select
              value={form.kind}
              onChange={(event) => {
                const kind = event.target.value;
                const allowed = setup.kinds[kind]?.slots ?? {};
                const slots = Object.fromEntries(
                  Object.entries(form.slots).filter(([slot]) => slot in allowed),
                );
                setForm({ ...form, kind, slots });
              }}
            >
              {Object.keys(setup.kinds).map((kind) => (
                <option key={kind} value={kind}>
                  {t(`kind.${kind}`)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('devices.room')}
            <select
              value={form.space_id ?? ''}
              onChange={(event) =>
                setForm({ ...form, space_id: Number(event.target.value) || null })
              }
            >
              <SpaceOptions spaces={setup.spaces} none={t('home.noRoom')} />
            </select>
          </label>
          {Object.keys(setup.kinds[form.kind]?.slots ?? {}).map((slot) => (
            <SlotField
              key={`${form.kind}-${slot}`}
              setup={setup}
              kind={form.kind}
              slot={slot}
              chosen={form.slots[slot]}
              onChoose={(id) => {
                const { [slot]: _, ...others } = form.slots;
                setForm({ ...form, slots: id === undefined ? others : { ...others, [slot]: id } });
              }}
            />
          ))}
          {flags.map((flag) => (
            <label key={flag} className="switch">
              <input
                type="checkbox"
                checked={form[flag]}
                onChange={(event) => setForm({ ...form, [flag]: event.target.checked })}
              />
              {t(`devices.${flag}`)}
            </label>
          ))}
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
                onClick={() => change(() => api.deleteDevice(editing))}
              >
                {t('common.delete')}
              </button>
            )}
          </div>
        </form>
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

interface SlotProps {
  setup: DeviceSetup;
  kind: string;
  slot: string;
  chosen: number | undefined;
  onChoose: (id: number | undefined) => void;
}

/** Search by name or address; offers only datapoints that fit. */
function SlotField({ setup, kind, slot, chosen, onChoose }: SlotProps) {
  const { t } = useTranslation();
  const definition = setup.kinds[kind]?.slots[slot];
  const choices = setup.datapoints.filter(
    (point) =>
      definition?.types.includes(point.value_type) &&
      (definition.command ? point.writable : point.readable),
  );
  const label = (point: { name: string; address: string }) => `${point.name} (${point.address})`;
  const current = choices.find((point) => point.id === chosen);
  const [text, setText] = useState(current ? label(current) : '');
  const listId = `choices-${slot}`;
  return (
    <label>
      {t(`slot.${slot}`)}
      <input
        list={listId}
        value={text}
        placeholder={t('devices.search')}
        ref={(input) => {
          const valid = text === '' || choices.some((point) => label(point) === text);
          input?.setCustomValidity(valid ? '' : t('devices.choose'));
        }}
        onChange={(event) => {
          setText(event.target.value);
          onChoose(choices.find((point) => label(point) === event.target.value)?.id);
        }}
      />
      <datalist id={listId}>
        {choices.map((point) => (
          <option key={point.id} value={label(point)} />
        ))}
      </datalist>
    </label>
  );
}
