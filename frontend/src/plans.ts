import type { Home, Plan, Space } from './api';
import { isContainer } from './home';

/** The plan and its place inside the visible area: `scale` screen pixels for each plan pixel. */
export interface View {
  scale: number;
  x: number;
  y: number;
}

export interface Size {
  width: number;
  height: number;
}

const MAX_ZOOM = 12;
/** Space around the plan, so symbols at its edge are not cut off. */
const MARGIN = 24;

export const fitScale = (plan: Size, area: Size) =>
  Math.max(
    0.01,
    Math.min((area.width - 2 * MARGIN) / plan.width, (area.height - 2 * MARGIN) / plan.height),
  );

/** Never smaller than the whole plan, and never pushed out of sight. */
export function keepInside(view: View, plan: Size, area: Size): View {
  const fit = fitScale(plan, area);
  const scale = Math.min(Math.max(view.scale, fit), fit * MAX_ZOOM);
  const place = (offset: number, length: number, room: number) =>
    length <= room - 2 * MARGIN
      ? (room - length) / 2
      : Math.min(MARGIN, Math.max(room - MARGIN - length, offset));
  return {
    scale,
    x: place(view.x, plan.width * scale, area.width),
    y: place(view.y, plan.height * scale, area.height),
  };
}

/** Zooms while the point under the finger or mouse stays where it is. */
export function zoomAt(
  view: View,
  factor: number,
  at: { x: number; y: number },
  plan: Size,
  area: Size,
): View {
  const fit = fitScale(plan, area);
  const scale = Math.min(Math.max(view.scale * factor, fit), fit * MAX_ZOOM);
  const ratio = scale / view.scale;
  const moved = { scale, x: at.x - (at.x - view.x) * ratio, y: at.y - (at.y - view.y) * ratio };
  return keepInside(moved, plan, area);
}

function above(spaces: Space[], id: number | null): number[] {
  const path: number[] = [];
  for (let next = id; next !== null; ) {
    path.push(next);
    next = spaces.find((space) => space.id === next)?.parent_id ?? null;
  }
  return path;
}

/** The plan that shows a room or floor: its own, else one above, inside, or with its devices. */
export function planFor(
  { plans, spaces, devices }: Pick<Home, 'plans' | 'spaces' | 'devices'>,
  spaceId: number | null,
): Plan | null {
  if (spaceId === null) return null;
  for (const id of above(spaces, spaceId)) {
    const plan = plans.find((candidate) => candidate.space_id === id);
    if (plan) return plan;
  }
  const inside = plans.find((plan) => above(spaces, plan.space_id).includes(spaceId));
  if (inside) return inside;
  const own = new Set(
    devices.filter((device) => device.space_id === spaceId).map((device) => device.id),
  );
  return (
    plans.find((plan) => plan.symbols.some((item) => item.device_id && own.has(item.device_id))) ??
    null
  );
}

/** Where the rooms view continues after a plan. */
export function roomLink(spaces: Space[], spaceId: number | null): string {
  const space = spaces.find((candidate) => candidate.id === spaceId);
  if (!space) return '#/raeume';
  return isContainer(space) ? `#/raeume/${space.id}` : `#/raum/${space.id}`;
}

/** Black or white, whichever is easier to read on the color. */
export function inkOn(color: string): string {
  const [red, green, blue] = [1, 3, 5].map((at) => {
    const part = Number.parseInt(color.slice(at, at + 2), 16) / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.18 ? '#1b1f24' : '#ffffff';
}
