import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type ImportAddress, type ImportPreview, type ImportStatus } from '../api';
import { ErrorText } from '../errors';
import { formatDate } from '../i18n';
import { useTask } from '../task';

const SHOWN = 100;

function Items({ title, items }: { title: string; items: string[] }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  return (
    <details>
      <summary>
        {title} ({items.length})
      </summary>
      <ul>
        {items.slice(0, SHOWN).map((item, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: names can repeat and the list never moves
          <li key={index}>{item}</li>
        ))}
        {items.length > SHOWN && <li>{t('common.more', { count: items.length - SHOWN })}</li>}
      </ul>
    </details>
  );
}

const lines = (addresses: ImportAddress[]) =>
  addresses.map(({ address, name, dpt }) => [address, name, dpt].filter(Boolean).join(' · '));

export function ImportCard({ onImported }: { onImported: () => void }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<ImportStatus | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState('');
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const { busy, error, run } = useTask();

  useEffect(() => {
    void run(async () => setStatus(await api.importStatus()));
  }, [run]);

  function upload(event: FormEvent) {
    event.preventDefault();
    if (file) void run(async () => setPreview(await api.uploadProject(file, password)));
  }

  function apply(token: string) {
    void run(async () => {
      setStatus(await api.applyImport(token));
      setPreview(null);
      setPassword('');
      onImported();
    });
  }

  return (
    <section className="card" aria-labelledby="import-title">
      <h2 id="import-title">{t('import.title')}</h2>
      {preview ? (
        <>
          <p>
            <strong>{preview.project_name}</strong>
            <br />
            {t('import.summary', {
              addresses: preview.addresses,
              spaces: preview.spaces.length,
              functions: preview.functions,
            })}
          </p>
          <Items title={t('import.new')} items={lines(preview.new)} />
          <Items
            title={t('import.changed')}
            items={preview.changed.map(
              (change) => `${change.subject}: ${change.old || '–'} → ${change.new}`,
            )}
          />
          <Items title={t('import.missing')} items={lines(preview.missing)} />
          <Items title={t('import.affected')} items={preview.affected} />
          <Items title={t('import.open')} items={lines(preview.open)} />
          <Items title={t('import.spaces')} items={preview.spaces} />
          <Items title={t('import.missingSpaces')} items={preview.missing_spaces} />
          <p className="hint">{t('import.kept')}</p>
          <ErrorText error={error} />
          <div className="actions">
            <button type="button" disabled={busy} onClick={() => apply(preview.token)}>
              {t('import.apply')}
            </button>
            <button
              type="button"
              className="quiet"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await api.discardImport();
                  setPreview(null);
                })
              }
            >
              {t('import.cancel')}
            </button>
          </div>
        </>
      ) : (
        <>
          <p>{t('import.intro')}</p>
          {status?.file_name && status.imported_at && (
            <p className="hint">
              {t('import.last', { file: status.file_name, date: formatDate(status.imported_at) })}
            </p>
          )}
          {status && status.affected.length > 0 && (
            <>
              <Items title={t('import.affected')} items={status.affected} />
              <p className="hint">{t('import.affectedHint')}</p>
            </>
          )}
          <form className="fields" onSubmit={upload}>
            <label>
              {t('import.file')}
              <input
                type="file"
                accept=".knxproj,.xml,.csv"
                required
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </label>
            <label>
              {t('import.password')}
              <input
                type="password"
                autoComplete="off"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            <ErrorText error={error} />
            <div className="actions">
              <button type="submit" disabled={busy}>
                {t(busy ? 'import.reading' : 'import.upload')}
              </button>
            </div>
          </form>
        </>
      )}
    </section>
  );
}
