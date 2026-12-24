import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type UpdateStatus } from '../api';
import { ErrorText } from '../errors';
import { formatDate } from '../i18n';

export function UpdateCard() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const run = useCallback(async (action: () => Promise<UpdateStatus>) => {
    setBusy(true);
    setError(null);
    try {
      setStatus(await action());
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void run(api.updates);
  }, [run]);

  return (
    <section className="card" aria-labelledby="update-title">
      <h2 id="update-title">{t('update.title')}</h2>
      {status && (
        <>
          <p>{t('update.current', { version: status.current_version })}</p>
          <UpdateResult status={status} />
          <label className="switch">
            <input
              type="checkbox"
              checked={status.enabled}
              disabled={busy}
              onChange={(event) => {
                const enabled = event.target.checked;
                void run(() => api.setUpdateCheck(enabled));
              }}
            />
            {t('update.weekly')}
          </label>
          <button type="button" disabled={busy} onClick={() => void run(api.checkUpdates)}>
            {t('update.checkNow')}
          </button>
        </>
      )}
      <ErrorText error={error} />
    </section>
  );
}

function UpdateResult({ status }: { status: UpdateStatus }) {
  const { t } = useTranslation();
  if (!status.checked_at) return <p>{t('update.never')}</p>;
  return (
    <>
      {status.update_available && status.release_url ? (
        <div className="notice">
          <strong>{t('update.available', { version: status.latest_version })}</strong>
          {status.notes && <pre>{status.notes}</pre>}
          <p>{t('update.how')}</p>
          <a href={status.release_url} target="_blank" rel="noreferrer">
            {t('update.changes')}
          </a>
        </div>
      ) : (
        !status.error && <p>{t('update.upToDate')}</p>
      )}
      {status.error && <p>{t('update.failed')}</p>}
      {status.scan_active === false && <p className="notice">{t('update.scanOff')}</p>}
      <p className="hint">{t('update.checkedAt', { date: formatDate(status.checked_at) })}</p>
    </>
  );
}
