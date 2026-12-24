import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type SimulatorAction } from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { useTask } from '../task';
import { ConnectionStatus } from './ConnectionStatus';
import { DatapointList } from './DatapointList';

export function SimulatorCard() {
  const { t } = useTranslation();
  const { drivers, datapoints } = useLive();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const { busy, error, run } = useTask();
  const driver = drivers.find((candidate) => candidate.type === 'simulator');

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
      {driver && (
        <>
          <ConnectionStatus driver={driver} />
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
          <DatapointList datapoints={datapoints.filter((point) => point.driver_id === driver.id)} />
        </>
      )}
    </section>
  );
}
