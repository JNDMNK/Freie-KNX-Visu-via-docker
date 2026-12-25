import i18next from 'i18next';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  api,
  type DeviceSetup,
  type Schedule,
  type ScheduleAction,
  type ScheduleInput,
  type ScheduleSetup,
} from '../api';
import { ErrorText } from '../errors';
import { formatDate } from '../i18n';
import {
  choiceOf,
  choicesOf,
  clock,
  DAILY,
  minuteOf,
  sameKind,
  WEEKEND,
  WORKDAYS,
  whenText,
} from '../schedule';
import { useTask } from '../task';
import { PlaceCard } from './PlaceCard';

const EMPTY: ScheduleInput = {
  name: '',
  enabled: true,
  days: DAILY,
  start: 'time',
  minute: 7 * 60,
  offset: 0,
  earliest: null,
  latest: null,
  actions: [],
};
const STARTS = ['time', 'sunrise', 'sunset'] as const;

export function SchedulesPage() {
  const [data, setData] = useState<{ schedules: ScheduleSetup; devices: DeviceSetup } | null>(null);
  const { error, run } = useTask();
  const reload = useCallback(async () => {
    const [schedules, devices] = await Promise.all([api.schedules(), api.deviceSetup()]);
    setData({ schedules, devices });
  }, []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);
  if (!data) return <ErrorText error={error} />;
  return (
    <>
      <SchedulesCard {...data.schedules} setup={data.devices} reload={reload} />
      <PlaceCard place={data.schedules.place} reload={reload} />
    </>
  );
}

interface CardProps extends ScheduleSetup {
  setup: DeviceSetup;
  reload: () => Promise<void>;
}

function SchedulesCard({ schedules, place, setup, reload }: CardProps) {
  const { t, i18n } = useTranslation();
  const [editing, setEditing] = useState<{ id: number | null; input: ScheduleInput } | null>(null);
  const [ran, setRan] = useState<{ name: string; error: string | null } | null>(null);
  const { busy, error, run } = useTask();

  function change(work: () => Promise<unknown>) {
    setRan(null);
    void run(async () => {
      await work();
      setEditing(null);
      await reload();
    });
  }

  const problem = (code: string) =>
    t(i18n.exists(`error.${code}`) ? `error.${code}` : 'error.unknown');
  const usable = setup.devices.filter((device) => choicesOf(device, setup).length > 0);
  return (
    <section className="card wide" aria-labelledby="schedules-title">
      <h2 id="schedules-title">{t('schedules.title')}</h2>
      <p>{t('schedules.intro')}</p>
      {!editing && usable.length === 0 && <p className="hint">{t('schedules.noDevices')}</p>}
      {!editing && usable.length > 0 && (
        <div className="actions">
          <button type="button" onClick={() => setEditing({ id: null, input: EMPTY })}>
            {t('schedules.add')}
          </button>
        </div>
      )}
      {editing && (
        <ScheduleForm
          key={editing.id}
          initial={editing.input}
          setup={setup}
          hasPosition={place.latitude !== null}
          busy={busy}
          onSave={(input) =>
            change(() =>
              editing.id === null ? api.addSchedule(input) : api.changeSchedule(editing.id, input),
            )
          }
          onCancel={() => setEditing(null)}
          onDelete={
            editing.id === null
              ? undefined
              : () => change(() => api.deleteSchedule(editing.id as number))
          }
        />
      )}
      <ErrorText error={error} />
      {ran && (
        <p role="status" className={ran.error ? 'error' : undefined}>
          {ran.name}: {ran.error ? problem(ran.error) : t('schedules.ran')}
        </p>
      )}
      {!editing && (
        <ul className="datapoints schedules">
          {schedules.map((schedule) => {
            const { id, next_run, last_run_at, last_error, ...input } = schedule;
            return (
              <li key={id}>
                <label className="switch">
                  <input
                    type="checkbox"
                    aria-label={t('schedules.enabled', { name: schedule.name })}
                    checked={schedule.enabled}
                    disabled={busy}
                    onChange={(event) => change(() => api.enableSchedule(id, event.target.checked))}
                  />
                </label>
                <button
                  type="button"
                  className="quiet name"
                  onClick={() => {
                    setRan(null);
                    setEditing({ id, input });
                  }}
                >
                  {schedule.name}
                  <span className="hint">{whenText(schedule)}</span>
                  <span className="hint">{actionsText(schedule, setup)}</span>
                  <span className="hint">
                    {!schedule.enabled
                      ? t('schedules.off')
                      : next_run
                        ? t('schedules.next', { date: formatDate(next_run) })
                        : t('schedules.never')}
                  </span>
                  {last_run_at && last_error && (
                    <span className="error">
                      {t('schedules.failed', { date: formatDate(last_run_at) })}{' '}
                      {problem(last_error)}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  className="quiet"
                  aria-label={t('schedules.runNamed', { name: schedule.name })}
                  disabled={busy || schedule.actions.length === 0}
                  onClick={() =>
                    change(async () => {
                      const result = await api.runSchedule(id);
                      setRan({ name: schedule.name, ...result });
                    })
                  }
                >
                  {t('schedules.run')}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function actionsText(schedule: Schedule, setup: DeviceSetup): string {
  const t = i18next.t;
  const texts = schedule.actions.map((action) => {
    const device = setup.devices.find((item) => item.id === action.device_id);
    const choice = device && choiceOf(action, choicesOf(device, setup));
    if (!device || !choice) return `${device?.name ?? ''}: ${t('schedules.changed')}`;
    const value = choice.range ? ` ${action.value} ${choice.range.unit}` : '';
    return `${device.name}: ${choice.text}${value}`;
  });
  if (texts.length === 0) return t('schedules.empty');
  if (texts.length <= 3) return texts.join(', ');
  return `${texts.slice(0, 2).join(', ')} ${t('common.more', { count: texts.length - 2 })}`;
}

interface FormProps {
  initial: ScheduleInput;
  setup: DeviceSetup;
  hasPosition: boolean;
  busy: boolean;
  onSave: (input: ScheduleInput) => void;
  onCancel: () => void;
  onDelete?: () => void;
}

function ScheduleForm({
  initial,
  setup,
  hasPosition,
  busy,
  onSave,
  onCancel,
  onDelete,
}: FormProps) {
  const { t } = useTranslation();
  const [form, setForm] = useState(initial);
  const set = (more: Partial<ScheduleInput>) => setForm({ ...form, ...more });
  const isSun = form.start !== 'time';
  const others = sameKind(form.actions, setup);
  const isComplete = form.actions.every((action) => {
    const device = setup.devices.find((item) => item.id === action.device_id);
    return device && choiceOf(action, choicesOf(device, setup));
  });

  function addDevice(id: number) {
    const device = setup.devices.find((item) => item.id === id);
    if (!device) return;
    const choices = choicesOf(device, setup);
    const last = form.actions.at(-1);
    // Usually all devices of one schedule get the same.
    const same = last && choiceOf(last, choices);
    const first = same ?? choices[0];
    if (!first) return;
    const value = last && same?.range ? last.value : first.value;
    set({ actions: [...form.actions, { device_id: id, slot: first.slot, value }] });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    onSave(form);
  }

  const limit = (name: 'earliest' | 'latest') => (
    <label>
      {t(`schedules.${name}`)}
      <input
        type="time"
        value={form[name] === null ? '' : clock(form[name])}
        onChange={(event) => set({ [name]: minuteOf(event.target.value) })}
      />
    </label>
  );

  return (
    <form className="fields" onSubmit={submit}>
      <label>
        {t('schedules.name')}
        <input
          required
          maxLength={200}
          placeholder={t('schedules.nameExample')}
          value={form.name}
          onChange={(event) => set({ name: event.target.value })}
        />
      </label>
      <fieldset>
        <legend>{t('schedules.days')}</legend>
        <div className="days">
          {DAILY.map((day) => (
            <button
              key={day}
              type="button"
              className="day"
              aria-pressed={form.days.includes(day)}
              aria-label={t(`schedules.dayLong.${day}`)}
              onClick={() =>
                set({
                  days: form.days.includes(day)
                    ? form.days.filter((item) => item !== day)
                    : [...form.days, day].sort(),
                })
              }
            >
              {t(`schedules.day.${day}`)}
            </button>
          ))}
        </div>
        <div className="actions">
          {(
            [
              ['daily', DAILY],
              ['workdays', WORKDAYS],
              ['weekend', WEEKEND],
            ] as const
          ).map(([name, days]) => (
            <button key={name} type="button" className="quiet" onClick={() => set({ days })}>
              {t(`schedules.${name}`)}
            </button>
          ))}
        </div>
      </fieldset>
      <label>
        {t('schedules.when')}
        <select
          value={form.start}
          onChange={(event) => set({ start: event.target.value as ScheduleInput['start'] })}
        >
          {STARTS.map((start) => (
            <option key={start} value={start}>
              {t(`schedules.start.${start}`)}
            </option>
          ))}
        </select>
      </label>
      {!isSun && (
        <label>
          {t('schedules.time')}
          <input
            type="time"
            required
            value={clock(form.minute)}
            onChange={(event) => set({ minute: minuteOf(event.target.value) ?? form.minute })}
          />
        </label>
      )}
      {isSun && !hasPosition && <p className="notice">{t('error.place_missing')}</p>}
      {isSun && (
        <>
          <label>
            {t('schedules.offset')}
            <input
              type="number"
              min={-180}
              max={180}
              required
              value={form.offset}
              onChange={(event) => set({ offset: Number(event.target.value) })}
            />
            <span className="hint">{t('schedules.offsetHint')}</span>
          </label>
          <div className="pair">
            {limit('earliest')}
            {limit('latest')}
          </div>
        </>
      )}
      <fieldset>
        <legend>{t('schedules.actions')}</legend>
        {form.actions.map((action, index) => (
          <ActionRow
            // biome-ignore lint/suspicious/noArrayIndexKey: the same device can be in the list twice
            key={index}
            action={action}
            setup={setup}
            onChange={(changed) =>
              set({
                actions: changed
                  ? form.actions.with(index, changed)
                  : form.actions.toSpliced(index, 1),
              })
            }
          />
        ))}
        <select
          aria-label={t('schedules.addDevice')}
          value=""
          onChange={(event) => addDevice(Number(event.target.value))}
        >
          <option value="">{t('schedules.addDevice')}</option>
          <DeviceOptions setup={setup} />
        </select>
        {others.length > 0 && (
          <div className="actions">
            <button
              type="button"
              className="quiet"
              onClick={() => set({ actions: [...form.actions, ...others] })}
            >
              {t('schedules.addSame', { count: others.length })}
            </button>
          </div>
        )}
      </fieldset>
      {form.actions.length > 0 && !isComplete && <p className="error">{t('schedules.repair')}</p>}
      <div className="actions">
        <button
          type="submit"
          disabled={
            busy ||
            form.days.length === 0 ||
            form.actions.length === 0 ||
            !isComplete ||
            (isSun && !hasPosition)
          }
        >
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

/** Everything that can be operated, by room. */
function DeviceOptions({ setup }: { setup: DeviceSetup }) {
  const { t } = useTranslation();
  const usable = setup.devices.filter((device) => choicesOf(device, setup).length > 0);
  const rooms = [...setup.spaces, { id: null, name: t('home.noRoom') }];
  return rooms.map((room) => {
    const inside = usable.filter((device) => device.space_id === room.id);
    if (inside.length === 0) return null;
    return (
      <optgroup key={room.id} label={room.name}>
        {inside.map((device) => (
          <option key={device.id} value={device.id}>
            {device.name}
          </option>
        ))}
      </optgroup>
    );
  });
}

interface RowProps {
  action: ScheduleAction;
  setup: DeviceSetup;
  onChange: (action: ScheduleAction | null) => void;
}

function ActionRow({ action, setup, onChange }: RowProps) {
  const { t } = useTranslation();
  const device = setup.devices.find((item) => item.id === action.device_id);
  if (!device) return null;
  const choices = choicesOf(device, setup);
  const chosen = choiceOf(action, choices);
  const room = setup.spaces.find((space) => space.id === device.space_id)?.name;
  const label = room ? `${device.name} (${room})` : device.name;
  return (
    <div className="action-row">
      <label>
        {label}
        <select
          value={chosen?.key ?? ''}
          onChange={(event) => {
            const next = choices.find((choice) => choice.key === event.target.value);
            if (next) onChange({ ...action, slot: next.slot, value: next.value });
          }}
        >
          {!chosen && <option value="">{t('schedules.changed')}</option>}
          {choices.map((choice) => (
            <option key={choice.key} value={choice.key}>
              {choice.text}
            </option>
          ))}
        </select>
      </label>
      {chosen?.range && (
        <label className="amount">
          {chosen.range.unit}
          <input
            type="number"
            required
            aria-label={`${label}: ${chosen.text} (${chosen.range.unit})`}
            min={chosen.range.low}
            max={chosen.range.high}
            step={chosen.range.step}
            value={String(action.value)}
            onChange={(event) => onChange({ ...action, value: event.target.valueAsNumber || 0 })}
          />
        </label>
      )}
      <button
        type="button"
        className="quiet danger"
        aria-label={t('schedules.remove', { name: label })}
        onClick={() => onChange(null)}
      >
        ✕
      </button>
    </div>
  );
}
