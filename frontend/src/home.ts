import i18next from 'i18next';
import type { Device, Home, Space } from './api';
import { formatNumber, formatValue } from './i18n';
import type { Datapoint, Value } from './live';

export type Points = Map<number, Datapoint>;

export interface Status {
  /** current: reported and valid. stale: no longer certain. unknown: never reported.
   * none: no status address. ready: a scene or push button, which has nothing to report. */
  state: 'current' | 'stale' | 'unknown' | 'none' | 'ready';
  text: string;
  /** Lit, open, closed blind, alarm. Null while nothing is certain. */
  active: boolean | null;
  /** Of a lit lamp, as `#rrggbb` or `#rrggbbww`. */
  color?: string;
}

export const CATEGORIES = ['light', 'shading', 'climate', 'security', 'scene', 'other'] as const;
const STATUS_SLOTS = [
  'switch_status',
  'brightness_status',
  'color_status',
  'color_temperature_status',
  'position_status',
  'value',
  'setpoint_status',
  'mode_status',
  'heating_status',
];
const BLACK = ['#000000', '#00000000'];
const CONTACTS = ['window', 'presence', 'alarm'];

export function point(device: Device, slot: string, points: Points): Datapoint | undefined {
  const id = device.slots[slot];
  return id === undefined ? undefined : points.get(id);
}

/** Only what the bus reported, in words. A sent command never shows up here. */
export function statusOf(device: Device, points: Points, online: boolean): Status {
  const t = i18next.t;
  if (device.category === 'scene' && !('value' in device.slots)) {
    return { state: 'ready', text: t(`device.ready.${device.kind}`), active: null };
  }
  if (!STATUS_SLOTS.some((slot) => slot in device.slots)) {
    return { state: 'none', text: t('device.noStatus'), active: null };
  }
  const known = STATUS_SLOTS.map((slot) => point(device, slot, points)).filter(
    (found) => found !== undefined && found.state !== 'unknown' && found.value !== null,
  ) as Datapoint[];
  if (known.length === 0) return { state: 'unknown', text: t('live.unknown'), active: null };
  const { text, active, color } = describe(device, points);
  if (!online || known.some((found) => found.state === 'stale')) {
    return { state: 'stale', text: t('live.stale', { value: text }), active: null };
  }
  return { state: 'current', text, active, ...(active && color ? { color } : {}) };
}

function describe(
  device: Device,
  points: Points,
): { text: string; active: boolean; color?: string } {
  const t = i18next.t;
  const value = (slot: string): Value | null => point(device, slot, points)?.value ?? null;
  if (device.kind === 'light' || device.kind === 'switch') {
    const [brightness, kelvin] = [value('brightness_status'), value('color_temperature_status')];
    const color = value('color_status') as string | null;
    const switched = value('switch_status');
    if (switched === null && brightness === null && color === null) {
      return { active: false, text: formatValue(kelvin, 'kelvin', 'K') };
    }
    const active = Boolean(
      switched ?? (brightness === null ? !BLACK.includes(String(color)) : Number(brightness) > 0),
    );
    const text = t(`value.switch.${active}`);
    return {
      active,
      ...(color && !BLACK.includes(color) ? { color } : {}),
      text: active && brightness !== null ? `${text}, ${formatNumber(Number(brightness))} %` : text,
    };
  }
  if (device.kind === 'blind') {
    const position = Number(value('position_status'));
    if (position <= 0) return { active: false, text: t('device.blindOpen') };
    if (position >= 100) return { active: true, text: t('device.blindClosed') };
    return { active: true, text: t('device.blindPart', { value: formatNumber(position) }) };
  }
  if (device.kind === 'heating') return describeHeating(value);
  const reported = value('value');
  if (typeof reported === 'boolean') {
    if (CONTACTS.includes(device.kind)) {
      const active = reported !== device.inverted;
      return { active, text: t(`device.${device.kind}.${active}`) };
    }
  }
  const source = point(device, 'value', points);
  return {
    active: reported === true,
    text: formatValue(reported, source?.value_type ?? 'switch', source?.unit ?? null),
  };
}

function describeHeating(value: (slot: string) => Value | null) {
  const t = i18next.t;
  const active = Number(value('heating_status')) > 0;
  const [measured, wanted, mode] = [value('value'), value('setpoint_status'), value('mode_status')];
  const parts = [
    measured !== null && `${formatNumber(Number(measured))} °C`,
    wanted !== null && t('device.wanted', { value: formatNumber(Number(wanted)) }),
  ].filter(Boolean);
  if (parts.length === 0) {
    parts.push(mode === null ? t(`device.heats.${active}`) : t(`mode.${mode}`));
  }
  return { active, text: parts.join(', ') };
}

/** What a tap on the symbol sends, or null when the current status is not certain. */
export function toggle(
  device: Device,
  points: Points,
  online: boolean,
): { slot: string; value: Value } | null {
  if ('scene' in device.slots && device.number) return { slot: 'scene', value: device.number };
  if ('press' in device.slots) return { slot: 'press', value: !device.inverted };
  const { active } = statusOf(device, points, online);
  if (active === null) return null;
  if ('switch' in device.slots) return { slot: 'switch', value: !active };
  if ('brightness' in device.slots) return { slot: 'brightness', value: active ? 0 : 100 };
  if ('move' in device.slots) return { slot: 'move', value: !active };
  if ('position' in device.slots) return { slot: 'position', value: active ? 0 : 100 };
  return null;
}

/** The slot that answers a command. */
export function answerSlot(device: Device, slot: string): string | undefined {
  const candidates = {
    switch: ['switch_status', 'brightness_status'],
    brightness: ['brightness_status', 'switch_status'],
    color: ['color_status'],
    color_temperature: ['color_temperature_status'],
    setpoint: ['setpoint_status'],
    mode: ['mode_status'],
    press: ['value'],
    move: ['position_status'],
    position: ['position_status'],
    slat: ['slat_status'],
  }[slot];
  return candidates?.find((candidate) => candidate in device.slots);
}

export interface Summary {
  lights: Device[];
  windows: Device[];
  alarms: Device[];
  temperatures: Device[];
  /** Devices whose status nobody can vouch for right now. */
  uncertain: Device[];
  temperatureText: string;
}

export function summarize(devices: Device[], points: Points, online: boolean): Summary {
  const isActive = (device: Device) => statusOf(device, points, online).active === true;
  const temperatures = devices.filter(
    (device) =>
      ['temperature', 'heating'].includes(device.kind) &&
      device.space_id !== null &&
      point(device, 'value', points)?.value != null &&
      statusOf(device, points, online).state === 'current',
  );
  const degrees = temperatures.map((device) => Number(point(device, 'value', points)?.value));
  const [low, high] = [Math.min(...degrees), Math.max(...degrees)].map((value) =>
    formatNumber(value),
  );
  return {
    lights: devices.filter((device) => device.kind === 'light' && isActive(device)),
    windows: devices.filter((device) => device.kind === 'window' && isActive(device)),
    alarms: devices.filter((device) => device.kind === 'alarm' && isActive(device)),
    temperatures,
    uncertain: devices.filter((device) =>
      ['stale', 'unknown'].includes(statusOf(device, points, online).state),
    ),
    temperatureText: degrees.length === 0 ? '' : `${low === high ? low : `${low} – ${high}`} °C`,
  };
}

export interface Room {
  id: number | null;
  name: string;
  /** Building and floor above it. */
  place: string;
  /** The ids of the spaces above it. */
  path: number[];
  devices: Device[];
}

/** All rooms in order. Buildings and floors only count when they contain devices themselves. */
export function roomsOf(home: Pick<Home, 'spaces' | 'devices'>): Room[] {
  const spaces = new Map(home.spaces.map((space) => [space.id, space]));
  const children = (parent: number | null) =>
    home.spaces.filter((space) =>
      parent === null
        ? space.parent_id === null || !spaces.has(space.parent_id)
        : space.parent_id === parent,
    );
  const rooms: Room[] = [];
  const visit = (space: Space, above: Space[]) => {
    const devices = home.devices.filter((device) => device.space_id === space.id);
    if (devices.length > 0 || !isContainer(space)) {
      rooms.push({
        id: space.id,
        name: space.name,
        place: above.map((item) => item.name).join(' · '),
        path: above.map((item) => item.id),
        devices,
      });
    }
    for (const child of children(space.id)) visit(child, [...above, space]);
  };
  for (const space of children(null)) visit(space, []);
  const homeless = home.devices.filter(
    (device) => device.space_id === null || !spaces.has(device.space_id),
  );
  if (homeless.length > 0) {
    rooms.push({
      id: null,
      name: i18next.t('home.noRoom'),
      place: '',
      path: [],
      devices: homeless,
    });
  }
  return rooms;
}

export const isContainer = (space: Space) =>
  ['building', 'floor', 'buildingpart'].includes(space.kind);

/** Scenes and push buttons, for the page and the part of the start page with them. */
export const scenesOf = (home: Pick<Home, 'devices'>) =>
  home.devices.filter((device) => device.category === 'scene');
