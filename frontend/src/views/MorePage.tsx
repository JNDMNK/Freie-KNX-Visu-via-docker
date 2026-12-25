import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Home, type Screen } from '../api';
import { ErrorText } from '../errors';
import { useInstall } from '../install';
import { useTask } from '../task';
import { MIN_PASSWORD_LENGTH } from './AccountForm';
import { TwoFactorCard } from './TwoFactorCard';
import { ViewChoice } from './ViewChoice';

interface Props {
  home: Home | null;
  screen: Screen;
  isAdmin: boolean;
  onView: (id: number | null) => void;
  onKiosk: () => void;
  onLogout: () => void;
}

export function MorePage({ home, screen, isAdmin, onView, onKiosk, onLogout }: Props) {
  const { t } = useTranslation();
  const { state, install } = useInstall();
  return (
    <main className="cards">
      {screen !== 'pc' && (
        <section className="card" aria-label={t('home.more')}>
          {screen === 'phone' && home && (
            <ViewChoice home={home} isAdmin={isAdmin} onView={onView} />
          )}
          <div className="actions">
            {isAdmin && (
              <a className="button" href="#/verwaltung/knx">
                {t('home.admin')}
              </a>
            )}
            <button type="button" className="quiet" onClick={onLogout}>
              {t('home.logout')}
            </button>
          </div>
        </section>
      )}
      {screen !== 'phone' && (
        <section className="card" aria-labelledby="kiosk-title">
          <h2 id="kiosk-title">{t('more.kiosk')}</h2>
          <p>{t('more.kioskIntro')}</p>
          {!window.isSecureContext && <p className="notice">{t('more.kioskInsecure')}</p>}
          <div className="actions">
            <button type="button" onClick={onKiosk}>
              {t('more.kioskStart')}
            </button>
          </div>
        </section>
      )}
      {state !== 'installed' && (
        <section className="card" aria-labelledby="install-title">
          <h2 id="install-title">{t('more.install')}</h2>
          <p>{t(`more.installing.${state}`)}</p>
          {state === 'offered' && (
            <div className="actions">
              <button type="button" onClick={() => void install()}>
                {t('more.install')}
              </button>
            </div>
          )}
        </section>
      )}
      <PasswordCard />
      <TwoFactorCard />
    </main>
  );
}

function PasswordCard() {
  const { t } = useTranslation();
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [problem, setProblem] = useState<'password_short' | 'password_mismatch' | null>(null);
  const [isDone, setDone] = useState(false);
  const { busy, error, run } = useTask();

  function submit(event: FormEvent) {
    event.preventDefault();
    const found =
      password.length < MIN_PASSWORD_LENGTH
        ? 'password_short'
        : password === repeat
          ? null
          : 'password_mismatch';
    setProblem(found);
    setDone(false);
    if (found) return;
    void run(async () => {
      await api.changePassword(current, password);
      for (const clear of [setCurrent, setPassword, setRepeat]) clear('');
      setDone(true);
    });
  }

  const field = (
    label: string,
    value: string,
    change: (value: string) => void,
    autoComplete: string,
  ) => (
    <label>
      {t(label)}
      <input
        type="password"
        required
        maxLength={256}
        autoComplete={autoComplete}
        value={value}
        onChange={(event) => change(event.target.value)}
      />
    </label>
  );
  return (
    <section className="card" aria-labelledby="password-title">
      <h2 id="password-title">{t('more.password')}</h2>
      <form className="fields" onSubmit={submit}>
        {field('more.passwordCurrent', current, setCurrent, 'current-password')}
        {field('more.passwordNew', password, setPassword, 'new-password')}
        <p className="hint">{t('field.passwordHint', { count: MIN_PASSWORD_LENGTH })}</p>
        {field('field.passwordRepeat', repeat, setRepeat, 'new-password')}
        {problem && (
          <p className="error" role="alert">
            {t(`error.${problem}`, { count: MIN_PASSWORD_LENGTH })}
          </p>
        )}
        <ErrorText error={error} />
        {isDone && <p role="status">{t('more.passwordDone')}</p>}
        <div className="actions">
          <button type="submit" disabled={busy}>
            {t('more.password')}
          </button>
        </div>
      </form>
    </section>
  );
}
