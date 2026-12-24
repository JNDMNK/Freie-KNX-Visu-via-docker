import { type ReactNode, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Device, type Home } from '../api';
import { ErrorText } from '../errors';
import { CATEGORIES, type Room, roomsOf, summarize } from '../home';
import { Icon } from '../icons';
import { useLive } from '../live';
import { useTask } from '../task';
import { DeviceTile } from './DeviceTile';
import { Dialog } from './Dialog';

/** `room` is the id from the address: undefined for the start page, "0" for devices without a room. */
export function HomePage({ room: roomId, isAdmin }: { room?: string; isAdmin: boolean }) {
  const { t } = useTranslation();
  const { generation } = useLive();
  const [home, setHome] = useState<Home | null>(null);
  const { error, run } = useTask();
  // biome-ignore lint/correctness/useExhaustiveDependencies: the server starts over after changes
  useEffect(() => {
    void run(async () => setHome(await api.home()));
  }, [run, generation]);

  if (!home) return <main className="home">{error ? <ErrorText error={error} /> : null}</main>;
  const rooms = roomsOf(home);
  const room = rooms.find((candidate) => String(candidate.id ?? 0) === roomId);
  if (roomId !== undefined && room) return <RoomPage room={room} />;

  const favorites = home.devices.filter((device) => device.favorite);
  const places = [...new Set(rooms.map((item) => item.place))];
  return (
    <main className="home">
      <Overview devices={home.devices} />
      {home.devices.length === 0 && (
        <p>
          {t(isAdmin ? 'home.empty' : 'home.noRights')}{' '}
          {isAdmin && <a href="#/verwaltung/raeume">{t('home.setUp')}</a>}
        </p>
      )}
      {favorites.length > 0 && <Tiles title={t('home.favorites')} devices={favorites} />}
      {places.map((place) => (
        <section key={place} className="group">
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

function RoomPage({ room }: { room: Room }) {
  const { t } = useTranslation();
  return (
    <main className="home">
      <div className="room-title">
        <a href="#/">‹ {t('home.back')}</a>
        <h2>{room.name}</h2>
        {room.place && <span className="hint">{room.place}</span>}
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
