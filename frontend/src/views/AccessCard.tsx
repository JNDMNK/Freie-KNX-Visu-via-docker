import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { type AccessCheck, type AccessState, api, type RemoteAccess } from '../api';
import { ErrorText } from '../errors';
import { formatDate } from '../i18n';
import { nginxConfig, splitAddress } from '../proxy';
import { useTask } from '../task';

const REFRESH_MS = 5000;

export function AccessCard() {
  const { t } = useTranslation();
  const [state, setState] = useState<AccessState | null>(null);
  const [form, setForm] = useState<RemoteAccess | null>(null);
  const [internal, setInternal] = useState(
    window.location.protocol === 'http:' ? window.location.host : '',
  );
  const [kind, setKind] = useState<'npm' | 'nginx'>('npm');
  const [manual, setManual] = useState('');
  const [checks, setChecks] = useState<AccessCheck[] | null>(null);
  const [isSaved, setSaved] = useState(false);
  const { busy, error, run } = useTask();
  const loading = useTask();

  const reload = useCallback(async () => {
    const found = await api.access();
    setState(found);
    setForm((old) => old ?? found.settings);
  }, []);
  const { run: load } = loading;
  useEffect(() => {
    void load(reload);
    const timer = setInterval(() => void load(reload), REFRESH_MS); // shows the proxy by itself
    return () => clearInterval(timer);
  }, [load, reload]);

  if (!state || !form) return <ErrorText error={loading.error} />;
  const set = (change: Partial<RemoteAccess>) => {
    setForm({ ...form, ...change });
    setSaved(false);
    setChecks(null);
  };
  const addProxy = (ip: string) => {
    if (!form.proxies.includes(ip)) set({ proxies: [...form.proxies, ip] });
  };
  const domain = form.domain?.trim() || 'knx.example.org';
  const server = splitAddress(internal);
  const host = server?.host ?? 'IP-DES-SERVERS';
  const port = server?.port ?? 3004;
  const isUnsaved = JSON.stringify(form) !== JSON.stringify(state.settings);
  const strangers = state.seen.filter((entry) => !form.proxies.includes(entry.ip));
  const trusted = [...state.fixed_proxies, ...form.proxies];

  function save() {
    void run(async () => {
      setForm(await api.saveAccess({ ...(form as RemoteAccess), domain: form?.domain || null }));
      setSaved(true);
      await reload();
    });
  }

  return (
    <section className="card wide" aria-labelledby="access-title">
      <h2 id="access-title">{t('access.title')}</h2>
      <p>{t('access.intro')}</p>
      <p className="notice">{t('access.risk')}</p>

      <h3>{t('access.step1')}</h3>
      <div className="fields">
        <label>
          {t('access.domain')}
          <input
            maxLength={253}
            autoCapitalize="none"
            spellCheck={false}
            value={form.domain ?? ''}
            onChange={(event) => set({ domain: event.target.value })}
          />
          <span className="hint">{t('access.domainHint')}</span>
        </label>
        <label>
          {t('access.internal')}
          <input
            autoCapitalize="none"
            spellCheck={false}
            placeholder="192.168.1.10:3004"
            value={internal}
            onChange={(event) => setInternal(event.target.value)}
          />
          <span className="hint">{t('access.internalHint')}</span>
        </label>
      </div>

      <h3>{t('access.step2')}</h3>
      <div className="fields">
        <label>
          {t('access.proxy')}
          <select value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
            <option value="npm">{t('access.kinds.npm')}</option>
            <option value="nginx">{t('access.kinds.nginx')}</option>
          </select>
        </label>
      </div>
      {kind === 'npm' ? (
        <>
          <p>{t('access.npmIntro')}</p>
          <Values
            rows={{
              domain,
              scheme: 'http',
              host,
              port: String(port),
              websocket: t('access.on'),
              exploits: t('access.on'),
            }}
          />
          <p>{t('access.npmSsl')}</p>
          <Values
            rows={{
              certificate: t('access.certificate'),
              force: t('access.on'),
              http2: t('access.on'),
            }}
          />
        </>
      ) : (
        <NginxFile text={nginxConfig(domain, host, port)} />
      )}
      <p className="hint">{t('access.router', { port })}</p>

      <h3>{t('access.step3')}</h3>
      <p>{t('access.why')}</p>
      {strangers.length === 0 && form.proxies.length === 0 && (
        <p className="hint">{t('access.none')}</p>
      )}
      <ul className="datapoints">
        {strangers.map((entry) => (
          <li key={entry.ip}>
            {t('access.seen', { ip: entry.ip, host: entry.host, date: formatDate(entry.at) })}
            <button type="button" onClick={() => addProxy(entry.ip)}>
              {t('access.trust')}
            </button>
          </li>
        ))}
        {form.proxies.map((ip) => (
          <li key={ip}>
            <strong>{ip}</strong>
            <button
              type="button"
              className="quiet"
              onClick={() => set({ proxies: form.proxies.filter((other) => other !== ip) })}
            >
              {t('access.remove')}
              <span className="unseen"> {ip}</span>
            </button>
          </li>
        ))}
        {state.fixed_proxies.map((ip) => (
          <li key={ip}>{t('access.fixed', { ip })}</li>
        ))}
      </ul>
      <details>
        <summary>{t('access.manual')}</summary>
        <form
          className="actions"
          onSubmit={(event) => {
            event.preventDefault();
            if (manual.trim()) addProxy(manual.trim());
            setManual('');
          }}
        >
          <input
            aria-label={t('access.manual')}
            placeholder="172.18.0.5"
            value={manual}
            onChange={(event) => setManual(event.target.value)}
          />
          <button type="submit" className="quiet">
            {t('access.add')}
          </button>
        </form>
      </details>

      <h3>{t('access.step4')}</h3>
      <label className="switch">
        <input
          type="checkbox"
          checked={form.admins_need_code}
          onChange={(event) => set({ admins_need_code: event.target.checked })}
        />
        {t('access.needCode')}
      </label>
      <p className="hint">{t('access.needCodeHint')}</p>

      <h3>{t('access.summary')}</h3>
      <ul>
        <li>{t('access.summaryDomain', { domain: form.domain || t('access.summaryNone') })}</li>
        <li>
          {t('access.summaryProxies', { proxies: trusted.join(', ') || t('access.summaryNone') })}
        </li>
        <li>
          {t('access.summaryCode', {
            rule: t(form.admins_need_code ? 'access.withCode' : 'access.withoutCode'),
          })}
        </li>
      </ul>
      <div className="actions">
        <button type="button" disabled={busy || !isUnsaved} onClick={save}>
          {t('common.save')}
        </button>
        {isSaved && !isUnsaved && <span role="status">{t('access.saved')}</span>}
      </div>

      <h3>{t('access.step5')}</h3>
      <p>{t('access.testHint')}</p>
      <div className="actions">
        <button
          type="button"
          disabled={busy || isUnsaved || !form.domain}
          onClick={() =>
            void run(async () => {
              setChecks(null);
              setChecks(await api.testAccess());
            })
          }
        >
          {t('access.test')}
        </button>
        {isUnsaved && <span className="hint">{t('access.unsaved')}</span>}
      </div>
      {busy && <p role="status">{t('access.testing')}</p>}
      {checks && (
        <ul className="datapoints">
          {checks.map((check) => (
            <li key={check.name}>
              <span>
                <strong>
                  {check.ok ? '✓' : '✗'} {t(`access.check.${check.name}`)}:{' '}
                  {t(check.ok ? 'access.good' : 'access.bad')}
                </strong>
                <span className="hint">
                  {t(`access.result.${check.name}.${check.result}`, {
                    detail: check.detail,
                    date: check.name === 'certificate' && check.ok ? day(check.detail) : '',
                  })}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      <ErrorText error={error} />
      <p className="hint">{t('access.rescue')}</p>
    </section>
  );
}

const day = (date: string | null) => (date ? new Date(date).toLocaleDateString('de-DE') : '');

/** Name and value as they stand in the Nginx Proxy Manager. */
function Values({ rows }: { rows: Record<string, string> }) {
  const { t } = useTranslation();
  return (
    <dl>
      {Object.entries(rows).map(([name, value]) => (
        <div key={name}>
          <dt>{t(`access.npm.${name}`)}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function NginxFile({ text }: { text: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState('');
  return (
    <>
      <p>{t('access.nginxIntro')}</p>
      <pre>{text}</pre>
      {window.isSecureContext && (
        <div className="actions">
          <button
            type="button"
            className="quiet"
            onClick={() => void navigator.clipboard.writeText(text).then(() => setCopied(text))}
          >
            {t(copied === text ? 'access.copied' : 'access.copy')}
          </button>
        </div>
      )}
    </>
  );
}
