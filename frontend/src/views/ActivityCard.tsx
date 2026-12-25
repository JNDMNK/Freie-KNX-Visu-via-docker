import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { type Activity, api } from '../api';
import { shownColor } from '../color';
import { ErrorText } from '../errors';
import { formatDateTime, formatValue } from '../i18n';
import { useTask } from '../task';

const SEARCH_MS = 300;

export function ActivityCard() {
  const { t, i18n } = useTranslation();
  const [search, setSearch] = useState('');
  const [entries, setEntries] = useState<Activity[]>([]);
  const [more, setMore] = useState(false);
  const { busy, error, run } = useTask();

  const load = useCallback(async () => {
    const page = await api.activity(search, null);
    setEntries(page.entries);
    setMore(page.more);
  }, [search]);
  useEffect(() => {
    const timer = setTimeout(() => void run(load), SEARCH_MS);
    return () => clearTimeout(timer);
  }, [run, load]);

  async function loadMore() {
    const page = await api.activity(search, entries.at(-1)?.id ?? null);
    setEntries([...entries, ...page.entries]);
    setMore(page.more);
  }

  function result({ error: code }: Activity): string {
    if (!code) return t('activity.sent');
    return t(i18n.exists(`error.${code}`) ? `error.${code}` : 'error.unknown');
  }

  return (
    <section className="card wide" aria-labelledby="activity-title">
      <h2 id="activity-title">{t('activity.title')}</h2>
      <p>{t('activity.intro')}</p>
      <div className="actions">
        <input
          type="search"
          className="grow"
          maxLength={100}
          aria-label={t('activity.search')}
          placeholder={t('activity.search')}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <button type="button" className="quiet" disabled={busy} onClick={() => void run(load)}>
          {t('activity.refresh')}
        </button>
      </div>
      <ErrorText error={error} />
      {entries.length > 0 ? (
        <div className="scroll">
          <table className="activity">
            <thead>
              <tr>
                {['time', 'who', 'device', 'room', 'command', 'result'].map((column) => (
                  <th key={column}>{t(`activity.${column}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id}>
                  <td>{formatDateTime(entry.at)}</td>
                  <td>{entry.is_panel ? t('activity.panel', { name: entry.who }) : entry.who}</td>
                  <td>{entry.device}</td>
                  <td>{entry.room}</td>
                  <td>
                    {entry.slot && `${t(`slot.${entry.slot}`)}: `}
                    {entry.value_type.startsWith('color') && typeof entry.value === 'string' && (
                      <i className="dot" style={{ background: shownColor(entry.value) }} />
                    )}
                    {entry.value === null
                      ? t('activity.invalid')
                      : formatValue(entry.value, entry.value_type, entry.unit)}
                  </td>
                  <td className={entry.error ? 'error' : undefined}>{result(entry)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        !busy && !error && <p className="hint">{t('activity.empty')}</p>
      )}
      {more && (
        <div className="actions">
          <button
            type="button"
            className="quiet"
            disabled={busy}
            onClick={() => void run(loadMore)}
          >
            {t('activity.more')}
          </button>
        </div>
      )}
    </section>
  );
}
