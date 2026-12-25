import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type HomeAssistantInput, type HomeAssistantStatus } from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { useTask } from '../task';
import { ConnectionStatus } from './ConnectionStatus';
import { FoundDevices } from './FoundDevices';

export function HomeAssistantPage() {
  const { drivers } = useLive();
  return (
    <>
      <ConnectionCard />
      {drivers.some((candidate) => candidate.type === 'home_assistant') && (
        <FoundDevices
          texts="homeAssistantSearch"
          search={api.searchHomeAssistant}
          take={async (chosen) => void (await api.takeHomeAssistant(chosen))}
        />
      )}
    </>
  );
}

function ConnectionCard() {
  const { t } = useTranslation();
  const { drivers } = useLive();
  const driver = drivers.find((candidate) => candidate.type === 'home_assistant');
  const [form, setForm] = useState<HomeAssistantInput>({ url: '' });
  const [hasToken, setHasToken] = useState(false);
  const [tested, setTested] = useState(false);
  const { busy, error, run } = useTask();
  const show = useCallback((status: HomeAssistantStatus) => {
    if (status.url) setForm({ url: status.url }); // without the token
    setHasToken(status.has_token);
  }, []);
  useEffect(() => {
    void run(async () => show(await api.homeAssistant()));
  }, [run, show]);

  function change(changes: Partial<HomeAssistantInput>) {
    setForm((current) => ({ ...current, ...changes }));
    setTested(false);
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void run(async () => show(await api.saveHomeAssistant(form)));
  }

  return (
    <section className="card" aria-labelledby="ha-title">
      <h2 id="ha-title">{t('homeAssistant.title')}</h2>
      {driver ? <ConnectionStatus driver={driver} /> : <p>{t('homeAssistant.intro')}</p>}
      <form className="fields" onSubmit={save}>
        <label>
          {t('homeAssistant.url')}
          <input
            required
            autoComplete="off"
            maxLength={300}
            placeholder="http://192.168.1.50:8123"
            value={form.url}
            onChange={(event) => change({ url: event.target.value })}
          />
        </label>
        <label>
          {t('homeAssistant.token')}
          <input
            type="password"
            autoComplete="off"
            maxLength={2000}
            required={!hasToken}
            value={form.token ?? ''}
            onChange={(event) => change({ token: event.target.value })}
          />
          <span className="hint">
            {t(hasToken ? 'homeAssistant.tokenStored' : 'homeAssistant.tokenHint')}
          </span>
        </label>
        <ErrorText error={error} />
        {tested && !error && <p role="status">✓ {t('knx.testOk')}</p>}
        <div className="actions">
          <button
            type="button"
            disabled={busy || !form.url}
            onClick={() => {
              setTested(false);
              void run(async () => {
                await api.testHomeAssistant(form);
                setTested(true);
              });
            }}
          >
            {t(busy ? 'knx.working' : 'knx.test')}
          </button>
          <button type="submit" disabled={busy}>
            {t('knx.save')}
          </button>
          {driver && (
            <button
              type="button"
              className="quiet"
              disabled={busy}
              onClick={() => void run(async () => void (await api.disconnectHomeAssistant()))}
            >
              {t('knx.disconnect')}
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
