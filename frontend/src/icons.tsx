import type { ReactNode } from 'react';

// Drawn for this project on a 24 x 24 grid.
const SHAPES: Record<string, ReactNode> = {
  light: (
    <path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.3 1.1 2.2h5c0-.9.4-1.6 1.1-2.2A6 6 0 0 0 12 3z" />
  ),
  switch: <path d="M5 5h14v14H5zM9.5 10v3M14.5 10v3" />,
  blind: <path d="M4 4h16M5.5 8h13M5.5 12h13M5.5 16h13M12 16v4" />,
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
  alarm: <path d="M12 4L2.8 20h18.4zM12 10v4.5M12 17v.5" />,
  meter: <path d="M4 17a8.5 8.5 0 1 1 16 0M12 15l4-5M4 17h16" />,
  value: <path d="M4 6h16v12H4zM8 10h8M8 14h5" />,
  star: <path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9-5.2-2.8-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z" />,
  room: <path d="M4 20V9l8-5 8 5v11zM10 20v-6h4v6" />,
};

export function Icon({ name }: { name: string }) {
  return (
    <svg className="symbol" viewBox="0 0 24 24" aria-hidden="true">
      {SHAPES[name] ?? SHAPES.value}
    </svg>
  );
}
