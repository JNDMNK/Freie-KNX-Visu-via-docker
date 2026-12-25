import type { Device, Space, ViewInput } from './api';

const screen = { start: null, tiles: 'medium', hidden: [] } as const;

export const newView = (): ViewInput => ({
  name: '',
  settings: {
    mode: 'both',
    start: 'raeume',
    pc: { ...screen, hidden: [] },
    tablet: { ...screen, hidden: [] },
    phone: { ...screen, hidden: [] },
    panel: { ...screen, hidden: [] },
  },
  spaces: [],
  plans: [],
  devices_shown: [],
  devices_left_out: [],
});

/** Whether a space belongs to the view, itself or through one above it. As in `access.py`. */
export function hasSpace(view: ViewInput, spaces: Space[], id: number | null): boolean {
  for (let next = id; next !== null; ) {
    if (view.spaces.includes(next)) return true;
    next = spaces.find((space) => space.id === next)?.parent_id ?? null;
  }
  return false;
}

export function hasDevice(view: ViewInput, spaces: Space[], device: Device): boolean {
  if (view.devices_shown.includes(device.id)) return true;
  return !view.devices_left_out.includes(device.id) && hasSpace(view, spaces, device.space_id);
}

const without = (ids: number[], id: number) => ids.filter((other) => other !== id);

export const toggled = (ids: number[], id: number) =>
  ids.includes(id) ? without(ids, id) : [...ids, id];

/** Shows a device or leaves it out. Only what differs from its room is an exception. */
export function setDevice(
  view: ViewInput,
  spaces: Space[],
  device: Device,
  shown: boolean,
): ViewInput {
  const isException = shown !== hasSpace(view, spaces, device.space_id);
  const add = (ids: number[], wanted: boolean) =>
    isException && wanted ? [...without(ids, device.id), device.id] : without(ids, device.id);
  return {
    ...view,
    devices_shown: add(view.devices_shown, shown),
    devices_left_out: add(view.devices_left_out, !shown),
  };
}

/** Another choice of rooms makes some exceptions pointless. */
export function toggleSpace(
  view: ViewInput,
  spaces: Space[],
  devices: Device[],
  id: number,
): ViewInput {
  const changed = { ...view, spaces: toggled(view.spaces, id) };
  const isInside = (deviceId: number) =>
    hasSpace(changed, spaces, devices.find((item) => item.id === deviceId)?.space_id ?? null);
  return {
    ...changed,
    devices_shown: view.devices_shown.filter((item) => !isInside(item)),
    devices_left_out: view.devices_left_out.filter(isInside),
  };
}
