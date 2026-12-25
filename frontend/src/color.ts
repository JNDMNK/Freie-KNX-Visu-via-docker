/** Hue in degrees, everything else from 0 to 1. */
export interface Color {
  hue: number;
  saturation: number;
  value: number;
  white: number;
}

/** The same choice as `COLORS` in `backend/app/panel/pages.py`. */
export const COLORS = {
  warmWhite: '#ffb46b',
  white: '#ffffff',
  red: '#ff0000',
  orange: '#ff7800',
  yellow: '#ffd200',
  green: '#00ff00',
  turquoise: '#00ffc8',
  blue: '#0000ff',
  violet: '#8c00ff',
  pink: '#ff0096',
} as const;

/** Lamps with a white channel of their own use it for white. */
export function presets(hasWhite: boolean): [name: string, color: string][] {
  return Object.entries(COLORS).map(([name, color]) => [
    name,
    !hasWhite ? color : name === 'white' ? '#000000ff' : `${color}00`,
  ]);
}

/** Reads `#rrggbb` or `#rrggbbww`. */
export function readColor(text: string): Color {
  const [red = 0, green = 0, blue = 0, white = 0] = [1, 3, 5, 7].map(
    (start) => Number.parseInt(text.slice(start, start + 2) || '0', 16) / 255,
  );
  const value = Math.max(red, green, blue);
  const range = value - Math.min(red, green, blue);
  let hue = 0;
  if (range > 0) {
    if (value === red) hue = ((green - blue) / range + 6) % 6;
    else if (value === green) hue = (blue - red) / range + 2;
    else hue = (red - green) / range + 4;
  }
  return { hue: hue * 60, saturation: value > 0 ? range / value : 0, value, white };
}

export function writeColor({ hue, saturation, value, white }: Color, hasWhite: boolean): string {
  const channel = (offset: number) => {
    const place = (offset + hue / 60) % 6;
    return value - value * saturation * Math.max(0, Math.min(place, 4 - place, 1));
  };
  const parts = [channel(5), channel(3), channel(1), ...(hasWhite ? [white] : [])];
  return `#${parts
    .map((part) =>
      Math.round(part * 255)
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`;
}

/** What the lamp looks like on a screen, with the white channel mixed in. */
export function shownColor(text: string): string {
  const parts = [1, 3, 5].map((start) => Number.parseInt(text.slice(start, start + 2), 16));
  const white = Number.parseInt(text.slice(7, 9) || '0', 16);
  const mixed = parts.map((part) => Math.min(255, part + white));
  return `rgb(${mixed.join(' ')})`;
}
