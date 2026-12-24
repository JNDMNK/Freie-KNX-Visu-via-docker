import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type SimulatorAction } from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { DatapointList } from './DatapointList';

export function SimulatorCard() {
  const { t } = useTranslation();
  const { online, drivers, datapoints } = useLive();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // The simulator is the only driver so far.
  const driver = drivers[0];

  const run = useCallback(async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
      setError(null);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }, []);

  // Another browser may switch the simulator too, so ask again when the driver comes or goes.
  const driverId = driver?.id;
  // biome-ignore lint/correctness/useExhaustiveDependencies: driverId is the trigger
  useEffect(() => {
    void run(async () => setEnabled((await api.simulator()).enabled));
  }, [run, driverId]);

  const act = (action: SimulatorAction) => void run(() => api.simulatorAction(action));

  return (
    <section className="card wide" aria-labelledby="simulator-title">
      <h2 id="simulator-title">{t('simulator.title')}</h2>
      <p>{t('simulator.intro')}</p>
      <label className="switch">
        <input
          type="checkbox"
          checked={enabled === true}
          disabled={busy || enabled === null}
          onChange={(event) => {
            const wanted = event.target.checked;
            void run(async () => setEnabled((await api.setSimulator(wanted)).enabled));
          }}
        />
        {t('simulator.enable')}
      </label>
      <ErrorText error={error} />
      {!online && <p className="notice">{t('live.offline')}</p>}
      {driver && (
        <>
          <p role="status" className={`connection ${online ? driver.state : 'disconnected'}`}>
            {t(online ? `live.driver.${driver.state}` : 'live.driver.unknown', {
              name: driver.name,
            })}
          </p>
          <div className="actions">
            {driver.state === 'disconnected' ? (
              <button type="button" disabled={busy} onClick={() => act('restore')}>
                {t('simulator.restore')}
              </button>
            ) : (
              <button type="button" disabled={busy} onClick={() => act('interrupt')}>
                {t('simulator.interrupt')}
              </button>
            )}
            <button type="button" disabled={busy} onClick={() => act('wall_switch')}>
              {t('simulator.wallSwitch')}
            </button>
          </div>
          <DatapointList datapoints={datapoints} />
        </>
      )}
    </section>
  );
}
