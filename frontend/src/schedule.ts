import i18next from 'i18next';
import type { Device, DeviceSetup, Schedule, ScheduleAction, ScheduleInput } from './api';
import { presets } from './color';
import { MODES, type Value } from './live';

export const DAILY = [0, 1, 2, 3, 4, 5, 6];
export const WORKDAYS = [0, 1, 2, 3, 4];
export const WEEKEND = [5, 6];

export interface NumberRange {
  low: number;
  high: number;
  step: number;
  unit: string;
}

/** Something a schedule can tell a device, with a value of its own or one to enter. */
export interface Choice {
  key: string;
  text: string;
  slot: string;
  value: Value;
  range?: NumberRange;
}

const PERCENT = { low: 0, high: 100, step: 1, unit: '%' };
const RANGES: Record<string, NumberRange & { start: number }> = {
  brightness: { ...PERCENT, start: 100 },
  position: { ...PERCENT, start: 100 },
  slat: { ...PERCENT, start: 50 },
  setpoint: { low: 5, high: 35, step: 0.5, unit: '°C', start: 21 },
  color_temperature: { low: 1000, high: 20000, step: 50, unit: 'K', start: 2700 },
};

export function choicesOf(device: Device, setup: Pick<DeviceSetup, 'datapoints'>): Choice[] {
  const t = i18next.t;
  const fixed = (slot: string, value: Value, text: string): Choice => ({
    key: `${slot}:${value}`,
    text,
    slot,
    value,
  });
  const has = (slot: string) => slot in device.slots;
  const found: Choice[] = [];
  if (has('switch')) {
    found.push(...[true, false].map((on) => fixed('switch', on, t(`command.switch.${on}`))));
  }
  if (has('move')) {
    found.push(...[true, false].map((down) => fixed('move', down, t(`command.up_down.${down}`))));
  }
  if (has('scene')) found.push(fixed('scene', device.number ?? 1, t('device.ready.scene')));
  if (has('press')) found.push(fixed('press', !device.inverted, t('device.ready.button')));
  for (const [slot, { start, ...range }] of Object.entries(RANGES)) {
    if (has(slot)) found.push({ key: slot, text: t(`device.${slot}`), slot, value: start, range });
  }
  if (has('mode')) {
    found.push(
      ...MODES.map((mode) => fixed('mode', mode, `${t('device.mode')}: ${t(`mode.${mode}`)}`)),
    );
  }
  if (has('color')) {
    const point = setup.datapoints.find((item) => item.id === device.slots.color);
    found.push(
      ...presets(point?.value_type === 'color_white').map(([name, color]) =>
        fixed('color', color, `${t('device.color')}: ${t(`color.${name}`)}`),
      ),
    );
  }
  return found;
}

/** The choice an action stands for, or undefined if the device cannot do it any more. */
export function choiceOf(action: ScheduleAction, choices: Choice[]): Choice | undefined {
  const same = choices.filter((choice) => choice.slot === action.slot);
  const [first] = same;
  // What a scene or push button sends always comes from the device.
  if (first && (first.range || ['scene', 'press'].includes(first.slot))) return first;
  return same.find((choice) => choice.value === action.value);
}

/** The same command for every other device of this kind that can take it. */
export function sameKind(actions: ScheduleAction[], setup: DeviceSetup): ScheduleAction[] {
  const last = actions.at(-1);
  const model = setup.devices.find((device) => device.id === last?.device_id);
  if (!last || !model || model.category === 'scene') return [];
  const used = new Set(actions.map((action) => action.device_id));
  return setup.devices
    .filter((device) => device.kind === model.kind && !used.has(device.id))
    .map((device) => ({ ...last, device_id: device.id }))
    .filter((action) => {
      const device = setup.devices.find((item) => item.id === action.device_id);
      return device && choiceOf(action, choicesOf(device, setup));
    });
}

const two = (value: number) => String(value).padStart(2, '0');

export const clock = (minute: number) => `${two(Math.floor(minute / 60))}:${two(minute % 60)}`;

/** Reads what a time field holds. Null while it is empty. */
export function minuteOf(text: string): number | null {
  const [hours, minutes] = text.split(':').map(Number);
  return text && hours !== undefined && minutes !== undefined ? hours * 60 + minutes : null;
}

export function daysText(days: number[]): string {
  const t = i18next.t;
  const key = days.join();
  if (key === DAILY.join()) return t('schedules.daily');
  if (key === WORKDAYS.join()) return t('schedules.workdays');
  if (key === WEEKEND.join()) return t('schedules.weekend');
  return days.map((day) => t(`schedules.day.${day}`)).join(', ');
}

/** When it runs, in words. */
export function whenText(schedule: Schedule | ScheduleInput): string {
  const t = i18next.t;
  const { start, offset, earliest, latest } = schedule;
  if (start === 'time') {
    return `${daysText(schedule.days)}, ${t('schedules.at', { time: clock(schedule.minute) })}`;
  }
  const event = t(`schedules.start.${start}`);
  const moved =
    offset === 0
      ? event
      : t(offset < 0 ? 'schedules.before' : 'schedules.after', { event, count: Math.abs(offset) });
  return [
    `${daysText(schedule.days)}, ${moved}`,
    earliest !== null && t('schedules.notBefore', { time: clock(earliest) }),
    latest !== null && t('schedules.notAfter', { time: clock(latest) }),
  ]
    .filter(Boolean)
    .join(', ');
}

/** Reads `52.5200, 13.4050` as maps show it, also with decimal commas: `52,52; 13,405`. */
export function readPosition(text: string): { latitude: number; longitude: number } | null {
  const decimal = String.raw`(-?\d{1,3}(?:[.,]\d+)?)`;
  const parts = new RegExp(
    `^\\s*${decimal}\\s*°?\\s*(?:[,;]\\s+|;|,|\\s)\\s*${decimal}\\s*°?\\s*$`,
  ).exec(text);
  if (!parts) return null;
  const [latitude = 0, longitude = 0] = parts
    .slice(1)
    .map((part) => Number(part.replace(',', '.')));
  return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? { latitude, longitude } : null;
}
