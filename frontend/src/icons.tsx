import type { ReactNode } from 'react';

// Drawn for this project on a 24 x 24 grid.
const SHAPES: Record<string, ReactNode> = {
  light: (
    <path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3z" />
  ),
  lightActive: (
    <path d="M9.5 18.5h5M10.5 21h3M12 6.5a4.8 4.8 0 0 0-2.8 8.7c.5.4.8.9.8 1.5h4c0-.6.3-1.1.8-1.5A4.8 4.8 0 0 0 12 6.5zM12 1.5v2M4.6 4.6L6 6M19.4 4.6L18 6M2 11.5h2M20 11.5h2" />
  ),
  switch: <path d="M5 5h14v14H5zM9.5 10v3M14.5 10v3" />,
  switchActive: <path d="M5 5h14v14H5zM9.5 9v5M14.5 9v5M3 3l-1-1M21 3l1-1M3 21l-1 1M21 21l1 1" />,
  blind: <path d="M4 4h16M5.5 8h13M5.5 12h13M5.5 16h13M12 16v4" />,
  blindActive: <path d="M4 4h16M5.5 6.5h13M5.5 9h13M5.5 11.5h13M5.5 14h13M5.5 16.5h13M5.5 19h13" />,
  temperature: <path d="M14 14.2V5a2 2 0 0 0-4 0v9.2a4 4 0 1 0 4 0zM12 9v8" />,
  setpoint: (
    <path d="M11 14.2V5a2 2 0 0 0-4 0v9.2a4 4 0 1 0 4 0zM9 9v8M20 8h-5M20 8l-2-2M20 8l-2 2" />
  ),
  humidity: <path d="M12 3.5s6 6.3 6 10.5a6 6 0 0 1-12 0c0-4.2 6-10.5 6-10.5z" />,
  wind: <path d="M3 9h11a2.5 2.5 0 1 0-2.5-2.5M3 13h15a2.5 2.5 0 1 1-2.5 2.5M3 17h7" />,
  illuminance: (
    <path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
  ),
  window: <path d="M5 3.5h14v17H5zM12 3.5v17M5 12h14" />,
  windowActive: <path d="M5 3.5h14v17H5M5 3.5l8 3v17l-8-3zM10 13v2" />,
  presence: <path d="M12 4a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM6 20v-2a6 6 0 0 1 12 0v2" />,
  presenceActive: (
    <path d="M12 6a2.6 2.6 0 1 0 0 5.2A2.6 2.6 0 0 0 12 6zM7 20v-1.500a5 5 0 0 1 10 0V20M4.5 5a7 7 0 0 0 0 7M19.5 5a7 7 0 0 1 0 7" />
  ),
  alarm: <path d="M12 4L2.8 20h18.4zM12 10v4.5M12 17v.5" />,
  meter: <path d="M4 17a8.5 8.5 0 1 1 16 0M12 15l4-5M4 17h16" />,
  value: <path d="M4 6h16v12H4zM8 10h8M8 14h5" />,
  plug: <path d="M8 3v5M16 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4" />,
  door: <path d="M6 20.500V3.500h12v17M3.5 20.500h17M14.5 12v.5" />,
  gate: <path d="M3 20V9l9-5 9 5v11M6 20v-9h12v9M6 14h12M6 17h12" />,
  fan: (
    <path d="M12 10.500a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM12 10.500C9 8 9.5 3.5 12 3.500s2.5 3.5 0 7zM13.3 12.700c3.7-1.3 7.3 1.3 6.1 3.500s-4.3.4-6.1-3.500zM10.7 12.700c-.7 3.9-4.9 5.6-6.1 3.500s1.9-3.9 6.1-3.500z" />
  ),
  pump: <path d="M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM8 7l12 5-12 5" />,
  arrow: <path d="M4 12h15M13 6l6 6-6 6" />,
  star: <path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z" />,
  plan: <path d="M3.5 5l5.5-2 6 2 5.5-2v16l-5.5 2-6-2-5.5 2zM9 3v16M15 5v16" />,
  more: <path d="M4 6.5h16M4 12h16M4 17.5h16" />,
  room: <path d="M4 20V9l8-5 8 5v11zM10 20v-6h4v6" />,
};

/** What an admin can choose for a symbol on a plan. */
export const CHOICES = [
  'light',
  'switch',
  'plug',
  'blind',
  'temperature',
  'setpoint',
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
  'room',
  'arrow',
];

/** Many symbols look different when active, so the state does not depend on the color. */
export const iconFor = (name: string, active: boolean | null) =>
  active && `${name}Active` in SHAPES ? `${name}Active` : name;

export function Icon({ name }: { name: string }) {
  return (
    <svg className="symbol" viewBox="0 0 24 24" aria-hidden="true">
      {SHAPES[name] ?? SHAPES.value}
    </svg>
  );
}
