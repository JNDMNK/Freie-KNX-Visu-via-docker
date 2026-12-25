import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type SessionState } from './api';
import { ErrorText } from './errors';
import { setTimeZone } from './i18n';
import { LiveProvider } from './live';
import { AccountForm } from './views/AccountForm';
import { Footer } from './views/Footer';
import { Main } from './views/Main';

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

  // Before anything below it shows a time.
  setTimeZone(state?.timezone ?? null);

  function begin(next: SessionState) {
    if (state?.setup_required && next.user) window.location.hash = '#/verwaltung/einrichtung';
    setState(next);
  }

  async function logout() {
    try {
      await api.logout();
    } finally {
      await load();
    }
  }

  if (state?.user && !error) {
    return (
      <LiveProvider onSignedOut={() => void load()}>
        <Main user={state.user} version={state.version} onLogout={() => void logout()} />
      </LiveProvider>
    );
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
  } else if (state) {
    const mode = state.setup_required ? 'setup' : 'login';
    content = <AccountForm key={mode} mode={mode} onDone={begin} />;
  }

  return (
    <>
      {content}
      <Footer version={null} />
    </>
  );
}
