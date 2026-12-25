import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Home, PARTS, type SessionState } from '../api';
import { ErrorText } from '../errors';
import { scenesOf } from '../home';
import { useKiosk } from '../kiosk';
import { useLive } from '../live';
import { planFor, roomLink } from '../plans';
import { useRoute } from '../route';
import { allowed, previewView, startPage, useScreen } from '../screen';
import { recall, remember } from '../storage';
import { AdminPage } from './AdminPage';
import { BottomBar } from './BottomBar';
import { DraftPage } from './DraftPage';
import { Footer } from './Footer';
import { HomePage, RoomPage, ScenesPage } from './HomePage';
import { MapPage } from './MapPage';
import { MorePage } from './MorePage';
import { Sidebar } from './Sidebar';
import { ViewChoice } from './ViewChoice';

interface Props {
  user: NonNullable<SessionState['user']>;
  version: string | null;
  onLogout: () => void;
}

const ROOM_PAGES = ['start', 'raeume', 'raum'];
const WIDE_PX = 1000;

/** Everything around the pages. The same view gets another frame on each class of devices. */
export function Main({ user, version, onLogout }: Props) {
  const { t } = useTranslation();
  const { online } = useLive();
  const screen = useScreen();
  const route = useRoute();
  const [visit, setVisit] = useState(0);
  const toStart = useCallback(() => {
    window.location.hash = '#/';
    window.scrollTo(0, 0);
    setVisit((count) => count + 1); // closes open dialogs as well
  }, []);
  const [kiosk, setKiosk] = useKiosk(toStart);
  const isAdmin = user.role === 'admin';
  const inAdmin = isAdmin && route[0] === 'verwaltung';
  const { home, error, chooseView } = useHome(inAdmin);
  const [sidebar, setSidebar] = useState(
    () => (recall('sidebar') ?? (window.innerWidth >= WIDE_PX ? 'open' : 'closed')) === 'open',
  );

  useEffect(() => {
    document.documentElement.dataset.screen = screen;
    return () => {
      delete document.documentElement.dataset.screen;
    };
  }, [screen]);

  const mode = home?.settings.mode;
  const asked = route[0] ?? '';
  useEffect(() => {
    if (mode !== 'both') return;
    if (asked === 'karte') remember('view', 'karte');
    if (ROOM_PAGES.includes(asked)) remember('view', 'raeume');
  }, [asked, mode]);

  const isPhone = screen === 'phone';
  // An address the view does not offer, such as an old bookmark, leads to its start page.
  const isClosed =
    mode === 'map' ? ROOM_PAGES.includes(asked) : mode === 'rooms' && asked === 'karte';
  let [page, detail, item] = route;
  if (home && (!page || isClosed)) {
    [page, detail] = startPage(home, screen, recall('view')).split('/');
    if (page === 'raeume' && isPhone) page = 'start';
  }

  const settings = home?.settings[screen];
  const plan = home?.plans.find((candidate) => String(candidate.id) === detail) ?? home?.plans[0];
  const isMap = page === 'karte' || page === 'vorschau';

  function content() {
    if (inAdmin) {
      return <AdminPage tab={detail} item={item} username={user.username} onSignedOut={onLogout} />;
    }
    if (page === 'mehr') {
      return (
        <MorePage
          home={home}
          screen={screen}
          isAdmin={isAdmin}
          onView={chooseView}
          onKiosk={() => {
            setKiosk(true);
            toStart();
          }}
          onLogout={onLogout}
        />
      );
    }
    if (!home || !settings) {
      return <main className="home">{error ? <ErrorText error={error} /> : null}</main>;
    }
    if (isAdmin && page === 'vorschau') return <DraftPage home={home} id={Number(detail)} />;
    if (isMap) return <MapPage home={home} plan={plan} />;
    if (page === 'szenen') return <ScenesPage home={home} />;
    if (page === 'raum') return <RoomPage home={home} id={Number(detail)} />;
    let parts = PARTS.filter((part) => !settings.hidden.includes(part));
    if (isPhone && page === 'raeume') parts = ['rooms'];
    // The menu of the phone leads to the rooms, so they do not have to follow the favorites.
    else if (isPhone && home.devices.some((device) => device.favorite)) {
      parts = parts.filter((part) => part !== 'rooms');
    }
    return <HomePage home={home} place={detail} parts={parts} isAdmin={isAdmin} />;
  }

  // Changing between map and rooms stays in the same room or on the same floor.
  const spaceId = page === 'raum' || page === 'raeume' ? Number(detail) || null : null;
  const mapPlan = home && planFor(home, spaceId);
  const links = {
    rooms: home && isMap && plan ? roomLink(home.spaces, plan.space_id) : '#/raeume',
    map: mapPlan ? `#/karte/${mapPlan.id}` : '#/karte',
  };
  const hasRooms = mode !== 'map' && (isAdmin || (home?.views.length ?? 0) > 0);
  const hasMap = mode === 'map' || (home?.plans.length ?? 0) > 0;
  const hasScenes = home !== null && scenesOf(home).length > 0;
  const showsSidebar = !isPhone && !inAdmin && home && (screen === 'pc' || sidebar);

  return (
    <>
      <header>
        {screen === 'tablet' && !inAdmin && (
          <button
            type="button"
            className="quiet"
            aria-expanded={sidebar}
            onClick={() => {
              remember('sidebar', sidebar ? 'closed' : 'open');
              setSidebar(!sidebar);
            }}
          >
            {t('home.sidebar')}
          </button>
        )}
        <h1>{inAdmin ? t('home.admin') : t('home.greeting', { name: user.username })}</h1>
        {!isPhone && !inAdmin && hasRooms && hasMap && (
          <nav className="views" aria-label={t('home.views')}>
            <a
              href={links.rooms}
              aria-current={ROOM_PAGES.includes(page ?? '') ? 'page' : undefined}
            >
              {t('home.rooms')}
            </a>
            <a href={links.map} aria-current={isMap ? 'page' : undefined}>
              {t('home.map')}
            </a>
          </nav>
        )}
        {kiosk ? (
          <button type="button" className="quiet" onClick={() => setKiosk(false)}>
            {t('more.kioskEnd')}
          </button>
        ) : (
          !isPhone && (
            <div className="actions">
              {!inAdmin && home && (
                <ViewChoice home={home} isAdmin={isAdmin} onView={chooseView} compact />
              )}
              {!inAdmin && (
                <a className="button" href="#/mehr">
                  {t('home.more')}
                </a>
              )}
              {isAdmin && (inAdmin || screen === 'pc') && (
                <a className="button" href={inAdmin ? '#/' : '#/verwaltung'}>
                  {t(inAdmin ? 'home.leaveAdmin' : 'home.admin')}
                </a>
              )}
              {screen === 'pc' && (
                <button type="button" className="quiet" onClick={onLogout}>
                  {t('home.logout')}
                </button>
              )}
            </div>
          )
        )}
      </header>
      {!online && <p className="notice offline">{t('live.offline')}</p>}
      <div className="shell">
        {showsSidebar && (
          <Sidebar home={home} page={page} plan={isMap ? plan : undefined} id={detail} />
        )}
        <div key={visit} className="page" data-tiles={settings?.tiles}>
          {content()}
          {(isPhone ? page === 'mehr' : !kiosk) && <Footer version={version} />}
        </div>
      </div>
      {isPhone && (
        <BottomBar
          page={page}
          hasRooms={hasRooms}
          hasMap={hasMap}
          hasScenes={hasScenes}
          links={links}
        />
      )}
    </>
  );
}

/** The chosen view, loaded again whenever the server says that something changed. */
function useHome(isPaused: boolean) {
  const { generation } = useLive();
  const [view, setView] = useState(() => previewView ?? (Number(recall('ansicht')) || null));
  const [home, setHome] = useState<Home | null>(null);
  const [error, setError] = useState<unknown>(null);

  // biome-ignore lint/correctness/useExhaustiveDependencies: the server starts over after changes
  useEffect(() => {
    if (isPaused) return; // the admin pages change it, so load it afterwards
    let isOld = false;
    api.home(view).then(
      (loaded) => {
        if (isOld) return;
        setError(null);
        setHome(allowed(loaded));
      },
      (caught) => {
        if (!isOld) setError(caught);
      },
    );
    return () => {
      isOld = true;
    };
  }, [view, generation, isPaused]);

  function chooseView(id: number | null) {
    remember('ansicht', id === null ? null : String(id));
    setView(id);
    window.location.hash = '#/';
  }
  return { home, error, chooseView };
}
