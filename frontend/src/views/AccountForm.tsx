import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError, api, type SessionState } from '../api';
import { ErrorText } from '../errors';
import { FirstRestore } from './BackupCard';

// Keep in step with MIN_PASSWORD_LENGTH in backend/app/security.py.
export const MIN_PASSWORD_LENGTH = 10;

type Problem = 'username_missing' | 'password_short' | 'password_mismatch';

interface Props {
  mode: 'setup' | 'login';
  onDone: (state: SessionState) => void;
}

export function AccountForm({ mode, onDone }: Props) {
  const { t } = useTranslation();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [code, setCode] = useState<string | null>(null); // null until the server asks for it
  const [problem, setProblem] = useState<Problem | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const isSetup = mode === 'setup';

  function findProblem(): Problem | null {
    if (!username.trim()) return 'username_missing';
    if (!isSetup) return null;
    if (password.length < MIN_PASSWORD_LENGTH) return 'password_short';
    return password === repeat ? null : 'password_mismatch';
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found = findProblem();
    setProblem(found);
    setError(null);
    if (found) return;
    setBusy(true);
    try {
      const name = username.trim();
      onDone(
        await (isSetup ? api.setup(name, password) : api.login(name, password, code ?? undefined)),
      );
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === 'code_required') setCode('');
      else setError(caught);
      setBusy(false);
    }
  }

  return (
    <main className="center">
      <form className="card" onSubmit={submit} noValidate>
        <img src="/icon.svg" alt="" width="56" height="56" />
        <h1>{t(`${mode}.title`)}</h1>
        {isSetup && <p>{t('setup.intro')}</p>}
        <label>
          {t('field.username')}
          <input
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            maxLength={64}
          />
        </label>
        <label>
          {t('field.password')}
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete={isSetup ? 'new-password' : 'current-password'}
            maxLength={256}
          />
        </label>
        {code !== null && (
          <label>
            {t('twoFactor.code')}
            <input
              // biome-ignore lint/a11y/noAutofocus: it appears as the answer to signing in
              autoFocus
              value={code}
              onChange={(event) => setCode(event.target.value)}
              autoComplete="one-time-code"
              autoCapitalize="none"
              maxLength={32}
            />
            <span className="hint">{t('twoFactor.codeHint')}</span>
          </label>
        )}
        {isSetup && (
          <>
            <p className="hint">{t('field.passwordHint', { count: MIN_PASSWORD_LENGTH })}</p>
            <label>
              {t('field.passwordRepeat')}
              <input
                type="password"
                value={repeat}
                onChange={(event) => setRepeat(event.target.value)}
                autoComplete="new-password"
                maxLength={256}
              />
            </label>
          </>
        )}
        {problem && (
          <p className="error" role="alert">
            {t(`error.${problem}`, { count: MIN_PASSWORD_LENGTH })}
          </p>
        )}
        <ErrorText error={error} />
        <button type="submit" disabled={busy}>
          {t(`${mode}.submit`)}
        </button>
      </form>
      {isSetup && (
        <details className="card">
          <summary>{t('setup.restore')}</summary>
          <p>{t('setup.restoreIntro')}</p>
          <FirstRestore onDone={async () => onDone(await api.session())} />
        </details>
      )}
    </main>
  );
}
