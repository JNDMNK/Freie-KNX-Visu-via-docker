import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type PanelTest } from '../api';
import { ErrorText } from '../errors';
import { formatDate } from '../i18n';
import { panelAddress } from '../panel-address';

const REFRESH_MS = 10_000;

export function PanelTestCard() {
  const { t } = useTranslation();
  const [tests, setTests] = useState<PanelTest[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const address = panelAddress('/panel/test');

  const load = useCallback(async () => {
    try {
      setTests(await api.panelTests());
      setError(null);
    } catch (caught) {
      setError(caught);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <section className="card" aria-labelledby="panel-title">
      <h2 id="panel-title">{t('panelTest.title')}</h2>
      <p>{t('panelTest.intro')}</p>
      <p>
        <a href={address} target="_blank" rel="noreferrer">
          {address}
        </a>
      </p>
      {tests?.length === 0 && <p className="hint">{t('panelTest.empty')}</p>}
      {tests?.map((test) => (
        <details key={test.run_id}>
          <summary>
            <strong>{test.results.Gesamt}</strong>
            <span className="hint">
              {t('panelTest.seen', { ip: test.client_ip, date: formatDate(test.last_seen_at) })}
            </span>
          </summary>
          <dl>
            {Object.entries(test.results).map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
            <div>
              <dt>{t('panelTest.agent')}</dt>
              <dd>{test.user_agent}</dd>
            </div>
          </dl>
        </details>
      ))}
      <ErrorText error={error} />
      <button type="button" onClick={() => void load()}>
        {t('panelTest.refresh')}
      </button>
    </section>
  );
}
