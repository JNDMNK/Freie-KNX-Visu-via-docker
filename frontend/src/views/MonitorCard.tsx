import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type KnxTelegram } from '../api';
import { ErrorText } from '../errors';
import { formatNumber, formatTime } from '../i18n';

const REFRESH_MS = 1000;
const KEPT = 200;

export function MonitorCard() {
  const { t } = useTranslation();
  const [running, setRunning] = useState(false);
  const [telegrams, setTelegrams] = useState<KnxTelegram[]>([]);
  const [filter, setFilter] = useState('');
  const [error, setError] = useState<unknown>(null);
  const last = useRef(0);

  useEffect(() => {
    if (!running) return;
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function poll() {
      try {
        const fresh = await api.knxTelegrams(last.current);
        if (stopped) return;
        setError(null);
        const newest = fresh.at(-1);
        if (newest) {
          last.current = newest.number;
          setTelegrams((shown) => [...fresh.toReversed(), ...shown].slice(0, KEPT));
        } else if (last.current > 0 && (await api.knxTelegrams(0)).length === 0) {
          last.current = 0; // the connection was restarted and counts from the beginning
        }
      } catch (caught) {
        setError(caught);
      }
      if (!stopped) timer = setTimeout(() => void poll(), REFRESH_MS);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [running]);

  const words = filter.toLowerCase();
  const visible = telegrams.filter((telegram) =>
    `${telegram.address} ${telegram.source} ${telegram.name ?? ''}`.toLowerCase().includes(words),
  );

  function valueText({ value, unit }: KnxTelegram): string {
    if (typeof value === 'boolean') return value ? '1' : '0';
    if (typeof value === 'number') return `${formatNumber(value)} ${unit ?? ''}`.trim();
    return value ?? '';
  }

  return (
    <section className="card wide" aria-labelledby="monitor-title">
      <h2 id="monitor-title">{t('monitor.title')}</h2>
      <p>{t('monitor.intro')}</p>
      <div className="actions">
        <button type="button" onClick={() => setRunning(!running)}>
          {t(running ? 'monitor.stop' : 'monitor.start')}
        </button>
        <input
          type="search"
          className="grow"
          aria-label={t('monitor.filter')}
          placeholder={t('monitor.filter')}
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
      </div>
      <ErrorText error={error} />
      {visible.length > 0 ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {['time', 'source', 'address', 'name', 'kind', 'value', 'raw'].map((column) => (
                  <th key={column}>{t(`monitor.${column}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((telegram) => (
                <tr key={`${telegram.number}-${telegram.at}`}>
                  <td>{formatTime(telegram.at)}</td>
                  <td>{telegram.outgoing ? t('monitor.own') : telegram.source}</td>
                  <td>{telegram.address}</td>
                  <td>{telegram.name}</td>
                  <td>{t(`monitor.kinds.${telegram.kind}`)}</td>
                  <td>{valueText(telegram)}</td>
                  <td>{telegram.raw}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="hint">{t(running ? 'monitor.waiting' : 'monitor.idle')}</p>
      )}
    </section>
  );
}
