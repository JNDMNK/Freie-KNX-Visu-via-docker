import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type SessionState } from './api';
import { ErrorText } from './errors';
import { LiveProvider, useLive } from './live';
import { AccountForm } from './views/AccountForm';
import { ImportCard } from './views/ImportCard';
import { KnxCard } from './views/KnxCard';
import { KnxDatapointsCard } from './views/KnxDatapointsCard';
import { MonitorCard } from './views/MonitorCard';
import { PanelTestCard } from './views/PanelTestCard';
import { SimulatorCard } from './views/SimulatorCard';
import { UpdateCard } from './views/UpdateCard';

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
        <Home user={state.user} onLogout={() => void logout()} />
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

const TABS = ['knx', 'simulator', 'system'] as const;
type Tab = (typeof TABS)[number];

function Home({ user, onLogout }: HomeProps) {
  const { t } = useTranslation();
  const { online } = useLive();
  return (
    <>
      <header>
        <h1>{t('home.greeting', { name: user.username })}</h1>
        <button type="button" className="quiet" onClick={onLogout}>
          {t('home.logout')}
        </button>
      </header>
      {!online && <p className="notice offline">{t('live.offline')}</p>}
      {user.role === 'admin' ? (
        <Admin />
      ) : (
        <main className="cards">
          <p>{t('home.noRights')}</p>
        </main>
      )}
    </>
  );
}

function Admin() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('knx');
  const [imports, setImports] = useState(0);
  return (
    <>
      <nav aria-label={t('tabs.label')}>
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            className="quiet"
            aria-current={tab === name ? 'page' : undefined}
            onClick={() => setTab(name)}
          >
            {t(`tabs.${name}`)}
          </button>
        ))}
      </nav>
      <main className="cards">
        {tab === 'knx' && (
          <>
            <KnxCard />
            <ImportCard onImported={() => setImports((count) => count + 1)} />
            <KnxDatapointsCard version={imports} />
            <MonitorCard />
          </>
        )}
        {tab === 'simulator' && <SimulatorCard />}
        {tab === 'system' && (
          <>
            <PanelTestCard />
            <UpdateCard />
          </>
        )}
      </main>
    </>
  );
}
