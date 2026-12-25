import { useTranslation } from 'react-i18next';
import type { Home, Plan } from '../api';
import { roomsOf, scenesOf, summarize } from '../home';
import { Icon } from '../icons';
import { useLive } from '../live';

interface Props {
  home: Home;
  page: string | undefined;
  /** The room that is open. */
  id: string | undefined;
  /** The plan that is open. */
  plan: Plan | undefined;
}

/** All rooms and plans at a glance, on large screens. */
export function Sidebar({ home, page, id, plan }: Props) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const rooms = home.settings.mode === 'map' ? [] : roomsOf(home);
  const places = [...new Set(rooms.map((room) => room.place))];
  return (
    <aside className="side">
      <nav aria-label={t('home.sidebar')}>
        {rooms.length > 0 && (
          <a href="#/raeume" aria-current={page === 'raeume' ? 'page' : undefined}>
            <Icon name="star" />
            {t('home.start')}
          </a>
        )}
        {scenesOf(home).length > 0 && (
          <a href="#/szenen" aria-current={page === 'szenen' ? 'page' : undefined}>
            <Icon name="scene" />
            {t('home.scenes')}
          </a>
        )}
        {places.map((place) => (
          <section key={place}>
            <h2>{place || t(places.length > 1 ? 'home.otherRooms' : 'home.rooms')}</h2>
            {rooms
              .filter((room) => room.place === place)
              .map((room) => {
                const lights = summarize(room.devices, points, online).lights.length;
                const isOpen = page === 'raum' && id === String(room.id ?? 0);
                return (
                  <a
                    key={room.id}
                    href={`#/raum/${room.id ?? 0}`}
                    aria-current={isOpen ? 'page' : undefined}
                  >
                    <Icon name="room" />
                    {room.name}
                    {lights > 0 && (
                      <span className="lit" title={t('home.lights', { count: lights })}>
                        <Icon name="lightActive" />
                      </span>
                    )}
                  </a>
                );
              })}
          </section>
        ))}
        {home.plans.length > 0 && (
          <section>
            <h2>{t('map.plans')}</h2>
            {home.plans.map((item) => (
              <a
                key={item.id}
                href={`#/karte/${item.id}`}
                aria-current={item === plan ? 'page' : undefined}
              >
                <Icon name="plan" />
                {item.name}
              </a>
            ))}
          </section>
        )}
      </nav>
    </aside>
  );
}
