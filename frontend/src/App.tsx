import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type SessionState } from './api';
import { ErrorText } from './errors';
import { LiveProvider, useLive } from './live';
import { useRoute } from './route';
import { AccountForm } from './views/AccountForm';
import { AdminPage } from './views/AdminPage';
import { HomePage } from './views/HomePage';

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

function Main({ user, onLogout }: HomeProps) {
  const { t } = useTranslation();
  const { online } = useLive();
  const [page, detail] = useRoute();
  const isAdmin = user.role === 'admin';
  const inAdmin = isAdmin && page === 'verwaltung';
  return (
    <>
      <header>
        <h1>{inAdmin ? t('home.admin') : t('home.greeting', { name: user.username })}</h1>
        <div className="actions">
          {isAdmin && (
            <a className="button" href={inAdmin ? '#/' : '#/verwaltung/knx'}>
              {t(inAdmin ? 'home.title' : 'home.admin')}
            </a>
          )}
          <button type="button" className="quiet" onClick={onLogout}>
            {t('home.logout')}
          </button>
        </div>
      </header>
      {!online && <p className="notice offline">{t('live.offline')}</p>}
      {inAdmin ? (
        <AdminPage tab={detail} />
      ) : (
        <HomePage room={page === 'raum' ? detail : undefined} isAdmin={isAdmin} />
      )}
    </>
  );
}
