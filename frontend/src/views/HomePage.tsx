import { type ReactNode, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Device, Home, PARTS } from '../api';
import { CATEGORIES, type Room, roomsOf, scenesOf, summarize } from '../home';
import { Icon } from '../icons';
import { useLive } from '../live';
import { planFor } from '../plans';
import { DeviceTile } from './DeviceTile';
import { Dialog } from './Dialog';

interface Props {
  home: Home;
  /** The id of a building or floor to show first. */
  place?: string;
  parts: readonly (typeof PARTS)[number][];
  isAdmin: boolean;
}

export function HomePage({ home, place: placeId, parts, isAdmin }: Props) {
  const { t } = useTranslation();
  const rooms = roomsOf(home);
  const target = useRef<HTMLElement>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when another place is asked for
  useEffect(() => target.current?.scrollIntoView(), [placeId]);

  const favorites = home.devices.filter((device) => device.favorite);
  const scenes = scenesOf(home);
  const places = [...new Set(rooms.map((item) => item.place))];
  const wanted = rooms.find((item) => item.path.includes(Number(placeId)))?.place;
  const isUnset = isAdmin && home.view === null;
  return (
    <main className="home">
      {parts.includes('overview') && <Overview devices={home.devices} />}
      {home.devices.length === 0 && (
        <p>
          {t(isUnset ? 'home.empty' : home.view === null ? 'home.noRights' : 'home.emptyView')}{' '}
          {isUnset && <a href="#/verwaltung/raeume">{t('home.setUp')}</a>}
        </p>
      )}
      {parts.includes('favorites') && favorites.length > 0 && (
        <Tiles title={t('home.favorites')} devices={favorites} />
      )}
      {parts.includes('scenes') && scenes.length > 0 && (
        <Tiles title={t('home.scenes')} devices={scenes} />
      )}
      {parts.includes('rooms') &&
        places.map((place) => (
          <section key={place} className="group" ref={place === wanted ? target : undefined}>
            <h2>{place || t(places.length > 1 ? 'home.otherRooms' : 'home.rooms')}</h2>
            <ul className="tiles">
              {rooms
                .filter((item) => item.place === place)
                .map((item) => (
                  <RoomLink key={item.id} room={item} />
                ))}
            </ul>
          </section>
        ))}
    </main>
  );
}

export function ScenesPage({ home }: { home: Home }) {
  const { t } = useTranslation();
  const scenes = scenesOf(home);
  return (
    <main className="home">
      {scenes.length > 0 ? (
        <Tiles title={t('home.scenes')} devices={scenes} />
      ) : (
        <p>{t('home.noScenes')}</p>
      )}
    </main>
  );
}

/** `id` 0 stands for the devices without a room. */
export function RoomPage({ home, id }: { home: Home; id: number }) {
  const { t } = useTranslation();
  const room = roomsOf(home).find((candidate) => (candidate.id ?? 0) === id);
  if (!room) {
    return (
      <main className="home">
        <p>{t('home.noSuchRoom')}</p>
        <a href="#/raeume">‹ {t('home.back')}</a>
      </main>
    );
  }
  const plan = planFor(home, room.id);
  return (
    <main className="home">
      <div className="room-title">
        <a href="#/raeume">‹ {t('home.back')}</a>
        <h2>{room.name}</h2>
        {room.place && <span className="hint">{room.place}</span>}
        {plan && <a href={`#/karte/${plan.id}`}>{t('map.show')}</a>}
      </div>
      <Overview devices={room.devices} />
      {room.devices.length === 0 && <p>{t('home.emptyRoom')}</p>}
      {CATEGORIES.map((category) => {
        const devices = room.devices.filter((device) => device.category === category);
        return (
          devices.length > 0 && (
            <Tiles key={category} title={t(`category.${category}`)} devices={devices} />
          )
        );
      })}
    </main>
  );
}

function Tiles({ title, devices }: { title: string; devices: Device[] }) {
  return (
    <section className="group" aria-label={title}>
      <h2>{title}</h2>
      <ul className="tiles">
        {devices.map((device) => (
          <DeviceTile key={device.id} device={device} />
        ))}
      </ul>
    </section>
  );
}

function RoomLink({ room }: { room: Room }) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const { lights, windows, temperatureText } = summarize(room.devices, points, online);
  const facts = [
    lights.length > 0 && t('home.lights', { count: lights.length }),
    windows.length > 0 && t('home.windows', { count: windows.length }),
    temperatureText,
  ].filter(Boolean);
  return (
    <li className={`tile ${lights.length > 0 ? 'active' : ''}`}>
      <span className="tile-icon">
        <Icon name="room" />
      </span>
      <a className="tile-text" href={`#/raum/${room.id ?? 0}`}>
        <strong>{room.name}</strong>
        <span>{facts.join(' · ') || t('home.devices', { count: room.devices.length })}</span>
      </a>
    </li>
  );
}

function Overview({ devices }: { devices: Device[] }) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const [open, setOpen] = useState<string | null>(null);
  const summary = summarize(devices, points, online);
  const chips: { key: string; icon: string; text: ReactNode; devices: Device[] }[] = [
    { key: 'alarms', icon: 'alarm', devices: summary.alarms },
    { key: 'lights', icon: 'light', devices: summary.lights },
    { key: 'windows', icon: 'windowActive', devices: summary.windows },
    { key: 'temperatures', icon: 'temperature', devices: summary.temperatures },
    { key: 'uncertain', icon: 'value', devices: summary.uncertain },
  ].map((chip) => ({
    ...chip,
    text:
      chip.key === 'temperatures'
        ? summary.temperatureText
        : t(`home.${chip.key}`, { count: chip.devices.length }),
  }));
  const chosen = chips.find((chip) => chip.key === open);
  return (
    <div className="chips">
      {chips
        .filter((chip) => chip.devices.length > 0)
        .map((chip) => (
          <button
            key={chip.key}
            type="button"
            className={`chip ${chip.key}`}
            onClick={() => setOpen(chip.key)}
          >
            <Icon name={chip.icon} />
            {chip.text}
          </button>
        ))}
      {chosen && (
        <Dialog title={t(`home.${chosen.key}Title`)} onClose={() => setOpen(null)}>
          <ul className="tiles">
            {chosen.devices.map((device) => (
              <DeviceTile key={device.id} device={device} />
            ))}
          </ul>
        </Dialog>
      )}
    </div>
  );
}
