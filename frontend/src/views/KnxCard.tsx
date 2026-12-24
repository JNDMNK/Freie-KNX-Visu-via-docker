import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError, api, type Gateway, KNX_MODES, type KnxInput, type KnxMode } from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { useTask } from '../task';
import { ConnectionStatus } from './ConnectionStatus';

const DEFAULTS: KnxInput = {
  mode: 'tunnel_udp',
  host: '',
  port: 3671,
  route_back: true,
  individual_address: null,
  multicast_group: '224.0.23.12',
};

async function readKeyring(file: File): Promise<string> {
  if (file.size > 1_000_000) throw new ApiError('keyring_unreadable');
  let binary = '';
  for (const byte of new Uint8Array(await file.arrayBuffer())) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function bestMode(gateway: Gateway): KnxMode {
  if (gateway.tunnel_secure) return 'tunnel_secure';
  if (gateway.tunnel_tcp) return 'tunnel_tcp';
  return gateway.tunnel_udp ? 'tunnel_udp' : 'routing';
}

export function KnxCard({ onSaved }: { onSaved: () => void }) {
  const { t } = useTranslation();
  const { drivers } = useLive();
  const driver = drivers.find((candidate) => candidate.type === 'knx');
  const [form, setForm] = useState<KnxInput>(DEFAULTS);
  const [hasKeyring, setHasKeyring] = useState(false);
  const [gateways, setGateways] = useState<Gateway[] | null>(null);
  const [tested, setTested] = useState(false);
  const { busy, error, run } = useTask();

  useEffect(() => {
    void run(async () => {
      const status = await api.knx();
      if (status.settings) setForm(status.settings);
      setHasKeyring(status.has_keyring);
    });
  }, [run]);

  function change(changes: Partial<KnxInput>) {
    setForm((current) => ({ ...current, ...changes }));
    setTested(false);
  }

  const tunnel = form.mode.startsWith('tunnel');
  const secure = form.mode.endsWith('_secure');
  // An empty field in the form means "not given".
  const input = (): KnxInput => ({
    ...form,
    individual_address: form.individual_address?.trim() || null,
  });

  function save(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const status = await api.saveKnx(input());
      setHasKeyring(status.has_keyring);
      if (status.settings) setForm(status.settings);
      onSaved();
    });
  }

  return (
    <section className="card" aria-labelledby="knx-title">
      <h2 id="knx-title">{t('knx.title')}</h2>
      {driver ? <ConnectionStatus driver={driver} /> : <p>{t('knx.intro')}</p>}

      <button
        type="button"
        disabled={busy}
        onClick={() => void run(async () => setGateways(await api.searchKnx()))}
      >
        {t('knx.search')}
      </button>
      {gateways?.length === 0 && <p className="notice">{t('knx.nothingFound')}</p>}
      {gateways?.map((gateway) => (
        <button
          key={`${gateway.host}:${gateway.port}`}
          type="button"
          className="quiet"
          onClick={() =>
            change({ host: gateway.host, port: gateway.port, mode: bestMode(gateway) })
          }
        >
          {t('knx.use', { name: gateway.name, host: gateway.host })}
        </button>
      ))}

      <form className="fields" onSubmit={save}>
        <label>
          {t('knx.mode')}
          <select
            value={form.mode}
            onChange={(event) => change({ mode: event.target.value as KnxMode })}
          >
            {KNX_MODES.map((mode) => (
              <option key={mode} value={mode}>
                {t(`knx.modes.${mode}`)}
              </option>
            ))}
          </select>
        </label>
        {tunnel ? (
          <>
            <label>
              {t('knx.host')}
              <input
                value={form.host ?? ''}
                placeholder="192.168.1.50"
                autoComplete="off"
                required
                onChange={(event) => change({ host: event.target.value })}
              />
            </label>
            <label>
              {t('knx.port')}
              <input
                type="number"
                min={1}
                max={65535}
                required
                value={form.port}
                onChange={(event) => change({ port: Number(event.target.value) })}
              />
            </label>
          </>
        ) : (
          <p className="notice">{t('knx.routingHint')}</p>
        )}
        {secure && (
          <>
            <label>
              {t('knx.keyring')}
              <input
                type="file"
                accept=".knxkeys"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) void run(async () => change({ keyring: await readKeyring(file) }));
                }}
              />
              {hasKeyring && <span className="hint">{t('knx.keyringStored')}</span>}
            </label>
            <label>
              {t('knx.keyringPassword')}
              <input
                type="password"
                autoComplete="off"
                value={form.keyring_password ?? ''}
                onChange={(event) => change({ keyring_password: event.target.value })}
              />
            </label>
          </>
        )}
        <details>
          <summary>{t('knx.advanced')}</summary>
          <div className="fields">
            {form.mode === 'tunnel_udp' && (
              <label className="switch">
                <input
                  type="checkbox"
                  checked={form.route_back}
                  onChange={(event) => change({ route_back: event.target.checked })}
                />
                {t('knx.routeBack')}
              </label>
            )}
            <label>
              {t('knx.individualAddress')}
              <input
                value={form.individual_address ?? ''}
                placeholder="1.1.250"
                pattern="\d{1,2}\.\d{1,2}\.\d{1,3}"
                onChange={(event) => change({ individual_address: event.target.value })}
              />
            </label>
            {!tunnel && (
              <label>
                {t('knx.multicast')}
                <input
                  value={form.multicast_group}
                  required
                  onChange={(event) => change({ multicast_group: event.target.value })}
                />
              </label>
            )}
          </div>
        </details>
        <ErrorText error={error} />
        {tested && !error && <p role="status">✓ {t('knx.testOk')}</p>}
        <div className="actions">
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setTested(false);
              void run(async () => {
                await api.testKnx(input());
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
              onClick={() => void run(async () => void (await api.disconnectKnx()))}
            >
              {t('knx.disconnect')}
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
