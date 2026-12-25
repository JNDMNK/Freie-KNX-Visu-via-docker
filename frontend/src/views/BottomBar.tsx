import { useTranslation } from 'react-i18next';
import { Icon } from '../icons';

interface Props {
  page: string | undefined;
  hasRooms: boolean;
  hasMap: boolean;
  hasScenes: boolean;
  links: { rooms: string; map: string };
}

/** The menu of the phone, always at the lower edge. Leaves out what the view does not offer. */
export function BottomBar({ page = '', hasRooms, hasMap, hasScenes, links }: Props) {
  const { t } = useTranslation();
  const items = [
    { key: 'start', icon: 'star', href: '#/start', pages: ['start'], shown: hasRooms },
    { key: 'rooms', icon: 'room', href: links.rooms, pages: ['raeume', 'raum'], shown: hasRooms },
    { key: 'map', icon: 'plan', href: links.map, pages: ['karte', 'vorschau'], shown: hasMap },
    { key: 'scenes', icon: 'scene', href: '#/szenen', pages: ['szenen'], shown: hasScenes },
    { key: 'more', icon: 'more', href: '#/mehr', pages: ['mehr', 'verwaltung'], shown: true },
  ];
  return (
    <nav className="bottom-bar" aria-label={t('home.menu')}>
      {items
        .filter((item) => item.shown)
        .map((item) => (
          <a
            key={item.key}
            href={item.href}
            aria-current={item.pages.includes(page) ? 'page' : undefined}
          >
            <Icon name={item.icon} />
            {t(`home.${item.key}`)}
          </a>
        ))}
    </nav>
  );
}
