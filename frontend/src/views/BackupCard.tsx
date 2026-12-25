import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type StoredBackup } from '../api';
import { ErrorText } from '../errors';
import { formatDate, formatNumber } from '../i18n';
import { useTask } from '../task';

// Keep in step with MIN_FILE_PASSWORD in backend/app/backup.py.
const MIN_FILE_PASSWORD = 8;

function PasswordField(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
  minLength?: number;
  children?: ReactNode;
}) {
  return (
    <label>
      {props.label}
      <input
        type="password"
        required
        minLength={props.minLength}
        maxLength={256}
        autoComplete={props.autoComplete}
        value={props.value}
        onChange={(event) => props.onChange(event.target.value)}
      />
      {props.children}
    </label>
  );
}

export function CreateBackupCard() {
  const { t } = useTranslation();
  const [own, setOwn] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [isDone, setDone] = useState(false);
  const { busy, error, run } = useTask();

  function submit(event: FormEvent) {
    event.preventDefault();
    setDone(false);
    void run(async () => {
      const file = URL.createObjectURL(await api.createBackup(own, password));
      const link = document.createElement('a');
      link.href = file;
      link.download = `knx-visu-${new Date().toLocaleDateString('sv')}.knxvisu`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(file), 60_000);
      for (const clear of [setOwn, setPassword, setRepeat]) clear('');
      setDone(true);
    });
  }

  return (
    <section className="card" aria-labelledby="backup-title">
      <h2 id="backup-title">{t('backup.title')}</h2>
      <p>{t('backup.intro')}</p>
      <form className="fields" onSubmit={submit}>
        <PasswordField
          label={t('backup.filePassword')}
          value={password}
          onChange={setPassword}
          autoComplete="new-password"
          minLength={MIN_FILE_PASSWORD}
        >
          <span className="hint">{t('backup.filePasswordHint', { count: MIN_FILE_PASSWORD })}</span>
        </PasswordField>
        <PasswordField
          label={t('backup.filePasswordRepeat')}
          value={repeat}
          onChange={setRepeat}
          autoComplete="new-password"
        />
        {repeat !== '' && repeat !== password && (
          <p className="error" role="alert">
            {t('error.password_mismatch')}
          </p>
        )}
        <PasswordField
          label={t('backup.ownPassword')}
          value={own}
          onChange={setOwn}
          autoComplete="current-password"
        />
        <ErrorText error={error} />
        {isDone && <p role="status">{t('backup.done')}</p>}
        <div className="actions">
          <button type="submit" disabled={busy || repeat !== password}>
            {t(busy ? 'backup.working' : 'backup.create')}
          </button>
        </div>
      </form>
    </section>
  );
}

export function RestoreCard({ onSignedOut }: { onSignedOut: () => void }) {
  const { t } = useTranslation();
  const [stored, setStored] = useState<StoredBackup[]>([]);
  const [source, setSource] = useState('file');
  const [file, setFile] = useState<File | null>(null);
  const [filePassword, setFilePassword] = useState('');
  const [own, setOwn] = useState('');
  const { busy, error, run } = useTask();

  const reload = useCallback(async () => setStored(await api.backups()), []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      if (source !== 'file') await api.restoreStored(source, own);
      else if (file) await api.restoreFile(file, own, filePassword);
      onSignedOut();
    });
  }

  return (
    <section className="card" aria-labelledby="restore-title">
      <h2 id="restore-title">{t('backup.restoreTitle')}</h2>
      <p>{t('backup.restoreIntro')}</p>
      <form className="fields" onSubmit={submit}>
        <label>
          {t('backup.source')}
          <select value={source} onChange={(event) => setSource(event.target.value)}>
            <option value="file">{t('backup.fromFile')}</option>
            {stored.map((item) => (
              <option key={item.name} value={item.name}>
                {t(`backup.reason.${item.reason}`, {
                  date: formatDate(item.created_at),
                  size: formatNumber(item.size / 1_000_000),
                })}
              </option>
            ))}
          </select>
        </label>
        {source === 'file' && (
          <BackupFile onFile={setFile} password={filePassword} onPassword={setFilePassword} />
        )}
        <PasswordField
          label={t('backup.ownPassword')}
          value={own}
          onChange={setOwn}
          autoComplete="current-password"
        />
        <p className="notice">{t('backup.warning')}</p>
        <ErrorText error={error} />
        <div className="actions">
          <button type="submit" disabled={busy}>
            {t(busy ? 'backup.working' : 'backup.restore')}
          </button>
        </div>
      </form>
    </section>
  );
}

function BackupFile(props: {
  onFile: (file: File | null) => void;
  password: string;
  onPassword: (password: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <label>
        {t('backup.file')}
        <input
          type="file"
          required
          accept=".knxvisu"
          onChange={(event) => props.onFile(event.target.files?.[0] ?? null)}
        />
      </label>
      <PasswordField
        label={t('backup.filePassword')}
        value={props.password}
        onChange={props.onPassword}
        autoComplete="off"
      />
    </>
  );
}

/** Moving to a new server: instead of creating the first account. */
export function FirstRestore({ onDone }: { onDone: () => Promise<void> }) {
  const { t } = useTranslation();
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState('');
  const { busy, error, run } = useTask();

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      if (file) await api.restoreFirst(file, password);
      await onDone();
    });
  }

  return (
    <form className="fields" onSubmit={submit}>
      <BackupFile onFile={setFile} password={password} onPassword={setPassword} />
      <ErrorText error={error} />
      <button type="submit" disabled={busy}>
        {t(busy ? 'backup.working' : 'backup.restore')}
      </button>
    </form>
  );
}
