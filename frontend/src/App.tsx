import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Home, type SessionState } from './api';
import { ErrorText } from './errors';
import { LiveProvider, useLive } from './live';
import { planFor, roomLink } from './plans';
import { useRoute } from './route';
import { useTask } from './task';
import { AccountForm } from './views/AccountForm';
import { AdminPage } from './views/AdminPage';
import { DraftPage } from './views/DraftPage';
import { HomePage, RoomPage } from './views/HomePage';
import { MapPage } from './views/MapPage';

// AGPL section 13: everyone who uses the app over the network gets the source.
const SOURCE_URL = 'https://github.com/JNDMNK/Freie-KNX-Visu-via-docker';

export function App() {
  const { t } = useTranslation();
  const [state, setState] = useState<SessionState | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      setState(await api.session());
    } catch (caught) {
      setError(caught);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function logout() {
    try {
      await api.logout();
    } finally {
      await load();
    }
  }

  let content = <main className="center">{t('app.loading')}</main>;
  if (error) {
    content = (
      <main className="center">
        <ErrorText error={error} />
        <button type="button" onClick={() => void load()}>
          {t('app.retry')}
        </button>
      </main>
    );
  } else if (state?.user) {
    content = (
      <LiveProvider onSignedOut={() => void load()}>
        <Main user={state.user} onLogout={() => void logout()} />
      </LiveProvider>
    );
  } else if (state) {
    const mode = state.setup_required ? 'setup' : 'login';
    content = <AccountForm key={mode} mode={mode} onDone={setState} />;
  }

  return (
    <>
      {content}
      <footer>
        KNX-Visu {state?.version}{' '}
        <a href={SOURCE_URL} target="_blank" rel="noreferrer">
          {t('app.source')}
        </a>
      </footer>
    </>
  );
}

interface HomeProps {
  user: NonNullable<SessionState['user']>;
  onLogout: () => void;
}

const VIEW_KEY = 'knxvisu.view';

function lastView(): string | null {
  try {
    return localStorage.getItem(VIEW_KEY);
  } catch {
    return null; // storage can be switched off
  }
}

function rememberView(view: string) {
  try {
    localStorage.setItem(VIEW_KEY, view);
  } catch {
    // Then the app starts with the rooms.
  }
}

function Main({ user, onLogout }: HomeProps) {
  const { t } = useTranslation();
  const { online, generation } = useLive();
  const [home, setHome] = useState<Home | null>(null);
  const { error, run } = useTask();
  const [route, detail, item] = useRoute();
  const isAdmin = user.role === 'admin';
  const inAdmin = isAdmin && route === 'verwaltung';
  const page = route ?? (home?.plans.length && lastView() === 'karte' ? 'karte' : 'raeume');
  const isMap = page === 'karte' || page === 'vorschau';

  // biome-ignore lint/correctness/useExhaustiveDependencies: the server starts over after changes
  useEffect(() => {
    if (inAdmin) return; // the admin pages change it, so load it afterwards
    void run(async () => setHome(await api.home()));
  }, [run, generation, inAdmin]);

  useEffect(() => {
    if (route === 'karte') rememberView('karte');
    if (route === 'raeume' || route === 'raum') rememberView('raeume');
  }, [route]);

  const plan = home?.plans.find((candidate) => String(candidate.id) === detail) ?? home?.plans[0];
  let content = <main className="home">{error ? <ErrorText error={error} /> : null}</main>;
  if (inAdmin) content = <AdminPage tab={detail} item={item} />;
  else if (home && isAdmin && page === 'vorschau')
    content = <DraftPage home={home} id={Number(detail)} />;
  else if (home && page === 'karte') content = <MapPage home={home} plan={plan} />;
  else if (home && page === 'raum') content = <RoomPage home={home} id={Number(detail)} />;
  else if (home) content = <HomePage home={home} place={detail} isAdmin={isAdmin} />;

  // Changing the view stays in the same room or on the same floor.
  const spaceId = page === 'raum' || page === 'raeume' ? Number(detail) || null : null;
  const mapPlan = home && planFor(home, spaceId);
  return (
    <>
      <header>
        <h1>{inAdmin ? t('home.admin') : t('home.greeting', { name: user.username })}</h1>
        {!inAdmin && home && home.plans.length > 0 && (
          <nav className="views" aria-label={t('home.views')}>
            <a
              href={isMap && plan ? roomLink(home.spaces, plan.space_id) : '#/raeume'}
              aria-current={isMap ? undefined : 'page'}
            >
              {t('home.rooms')}
            </a>
            <a
              href={mapPlan ? `#/karte/${mapPlan.id}` : '#/karte'}
              aria-current={isMap ? 'page' : undefined}
            >
              {t('home.map')}
            </a>
          </nav>
        )}
        <div className="actions">
          {isAdmin && (
            <a className="button" href={inAdmin ? '#/' : '#/verwaltung/knx'}>
              {t(inAdmin ? 'home.leaveAdmin' : 'home.admin')}
            </a>
          )}
          <button type="button" className="quiet" onClick={onLogout}>
            {t('home.logout')}
          </button>
        </div>
      </header>
      {!online && <p className="notice offline">{t('live.offline')}</p>}
      {content}
    </>
  );
}
