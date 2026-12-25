import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type DeviceInput, type DeviceSetup } from '../api';
import { SpaceOptions } from './RoomsCard';

export const EMPTY_DEVICE: DeviceInput = {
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

interface FormProps {
  setup: DeviceSetup;
  initial: DeviceInput;
  busy: boolean;
  onSave: (input: DeviceInput) => void;
  onCancel: () => void;
  onDelete?: () => void;
}

/** Used for new and existing devices, on the page with the devices and in the plan editor. */
export function DeviceForm({ setup, initial, busy, onSave, onCancel, onDelete }: FormProps) {
  const { t } = useTranslation();
  const [form, setForm] = useState(initial);
  const [found, setFound] = useState<Record<string, number>>({});

  function choose(slot: string, id: number | undefined) {
    const { [slot]: _, ...others } = form.slots;
    setForm({ ...form, slots: id === undefined ? others : { ...others, [slot]: id } });
    if (id === undefined) return;
    // Only a help: without an answer the admin chooses the others by hand.
    api.matchingSlots(id, form.kind).then(setFound, () => setFound({}));
  }

  const allowedSlots = setup.kinds[form.kind]?.slots ?? {};
  const matching = Object.entries(found).filter(
    ([slot]) => slot in allowedSlots && !(slot in form.slots),
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    onSave(form);
  }

  const flags = [
    'favorite',
    'hidden',
    ...(Object.values(setup.kinds[form.kind]?.slots ?? {}).some((slot) => slot.command)
      ? ['confirm']
      : []),
    ...(CONTACTS.includes(form.kind) ? ['inverted'] : []),
  ] as ('favorite' | 'hidden' | 'confirm' | 'inverted')[];

  return (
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
          onChange={(event) => setForm({ ...form, space_id: Number(event.target.value) || null })}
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
          onChoose={(id) => choose(slot, id)}
        />
      ))}
      {matching.length > 0 && (
        <div className="notice">
          <p>{t('devices.matching')}</p>
          <ul>
            {matching.map(([slot, id]) => {
              const found = setup.datapoints.find((point) => point.id === id);
              return (
                <li key={slot}>
                  {t(`slot.${slot}`)}: {found?.name} ({found?.address})
                </li>
              );
            })}
          </ul>
          <div className="actions">
            <button
              type="button"
              onClick={() =>
                setForm({ ...form, slots: { ...Object.fromEntries(matching), ...form.slots } })
              }
            >
              {t('devices.takeMatching')}
            </button>
          </div>
        </div>
      )}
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
        <button type="button" className="quiet" onClick={onCancel}>
          {t('common.cancel')}
        </button>
        {onDelete && (
          <button type="button" className="quiet danger" disabled={busy} onClick={onDelete}>
            {t('common.delete')}
          </button>
        )}
      </div>
    </form>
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
  // Follows a choice that came from elsewhere, such as an accepted suggestion.
  const chosenLabel = current && label(current);
  useEffect(() => {
    if (chosenLabel) setText(chosenLabel);
  }, [chosenLabel]);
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
