import shapes from './icons.json';

// Drawn for this project on a 24 x 24 grid. The panel has a copy of the file.
const SHAPES: Record<string, string> = shapes;

/** What an admin can choose for a symbol on a plan. */
export const CHOICES = [
  'light',
  'switch',
  'plug',
  'blind',
  'temperature',
  'setpoint',
  'heating',
  'humidity',
  'wind',
  'illuminance',
  'window',
  'door',
  'gate',
  'presence',
  'alarm',
  'meter',
  'fan',
  'pump',
  'value',
  'star',
  'scene',
  'button',
  'room',
  'arrow',
];

/** Many symbols look different when active, so the state does not depend on the color. */
export const iconFor = (name: string, active: boolean | null) =>
  active && `${name}Active` in SHAPES ? `${name}Active` : name;

export function Icon({ name }: { name: string }) {
  return (
    <svg className="symbol" viewBox="0 0 24 24" aria-hidden="true">
      <path d={SHAPES[name] ?? SHAPES.value} />
    </svg>
  );
}
