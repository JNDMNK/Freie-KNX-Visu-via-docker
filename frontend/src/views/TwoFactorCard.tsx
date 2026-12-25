import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type TwoFactor } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';

type Step = { name: 'enable'; secret: string; picture: string } | { name: 'renew' | 'off' };

export function TwoFactorCard() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<TwoFactor | null>(null);
  const [step, setStep] = useState<Step | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const { busy, error, run } = useTask();

  const reload = useCallback(async () => setStatus(await api.twoFactor()), []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);

  function open(next: Step | null) {
    setStep(next);
    setPassword('');
    setCode('');
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!step) return;
    void run(async () => {
      if (step.name === 'enable') {
        setCodes((await api.enableTwoFactor(password, step.secret, code)).codes);
      } else if (step.name === 'renew') {
        setCodes((await api.renewRecoveryCodes(password)).codes);
      } else {
        await api.disableTwoFactor(password);
      }
      open(null);
      await reload();
    });
  }

  return (
    <section className="card" aria-labelledby="two-factor-title">
      <h2 id="two-factor-title">{t('twoFactor.title')}</h2>
      <p>{t('twoFactor.intro')}</p>
      {codes && (
        <div className="notice">
          <h3>{t('twoFactor.codes')}</h3>
          <p>{t('twoFactor.codesHint')}</p>
          <pre>{codes.join('\n')}</pre>
          <div className="actions">
            <button type="button" onClick={() => setCodes(null)}>
              {t('twoFactor.codesDone')}
            </button>
          </div>
        </div>
      )}
      {!codes && step && (
        <form className="fields" onSubmit={submit}>
          {step.name === 'enable' && (
            <>
              <p>{t('twoFactor.scan')}</p>
              <img src={step.picture} alt={t('twoFactor.picture')} width="220" height="220" />
              <p className="hint">{t('twoFactor.manual')}</p>
              <p>
                <code>{step.secret.match(/.{4}/g)?.join(' ')}</code>
              </p>
              <label>
                {t('twoFactor.code')}
                <input
                  required
                  inputMode="numeric"
                  maxLength={7}
                  autoComplete="one-time-code"
                  value={code}
                  onChange={(event) => setCode(event.target.value)}
                />
              </label>
            </>
          )}
          <label>
            {t('field.password')}
            <input
              type="password"
              required
              maxLength={256}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          <div className="actions">
            <button type="submit" disabled={busy}>
              {t(step.name === 'enable' ? 'twoFactor.confirm' : `twoFactor.${step.name}`)}
            </button>
            <button type="button" className="quiet" onClick={() => open(null)}>
              {t('common.cancel')}
            </button>
          </div>
        </form>
      )}
      {!codes && !step && status && (
        <>
          {status.enabled && (
            <p>
              <strong>{t('twoFactor.on', { count: status.recovery_codes })}</strong>
            </p>
          )}
          <div className="actions">
            {status.enabled ? (
              <>
                <button type="button" className="quiet" onClick={() => open({ name: 'renew' })}>
                  {t('twoFactor.renew')}
                </button>
                <button
                  type="button"
                  className="quiet danger"
                  onClick={() => open({ name: 'off' })}
                >
                  {t('twoFactor.off')}
                </button>
              </>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void run(async () => open({ name: 'enable', ...(await api.startTwoFactor()) }))
                }
              >
                {t('twoFactor.start')}
              </button>
            )}
          </div>
        </>
      )}
      <ErrorText error={error} />
    </section>
  );
}
