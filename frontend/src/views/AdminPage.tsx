import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type DeviceSetup } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { DevicesCard } from './DevicesCard';
import { ImportCard } from './ImportCard';
import { KnxCard } from './KnxCard';
import { KnxDatapointsCard } from './KnxDatapointsCard';
import { MonitorCard } from './MonitorCard';
import { PanelTestCard } from './PanelTestCard';
import { RoomsCard } from './RoomsCard';
import { SimulatorCard } from './SimulatorCard';
import { SuggestionsCard } from './SuggestionsCard';
import { UpdateCard } from './UpdateCard';

const TABS = ['knx', 'raeume', 'simulator', 'system'] as const;

export function AdminPage({ tab = 'knx' }: { tab?: string }) {
  const { t } = useTranslation();
  const [imports, setImports] = useState(0);
  return (
    <>
      <nav aria-label={t('tabs.label')}>
        {TABS.map((name) => (
          <a
            key={name}
            href={`#/verwaltung/${name}`}
            aria-current={tab === name ? 'page' : undefined}
          >
            {t(`tabs.${name}`)}
          </a>
        ))}
      </nav>
      <main className="cards">
        {tab === 'knx' && (
          <>
            <KnxCard />
            <ImportCard onImported={() => setImports((count) => count + 1)} />
            <KnxDatapointsCard version={imports} />
            <MonitorCard />
          </>
        )}
        {tab === 'raeume' && <RoomSetup />}
        {tab === 'simulator' && <SimulatorCard />}
        {tab === 'system' && (
          <>
            <PanelTestCard />
            <UpdateCard />
          </>
        )}
      </main>
    </>
  );
}

function RoomSetup() {
  const [setup, setSetup] = useState<DeviceSetup | null>(null);
  const { error, run } = useTask();
  const reload = useCallback(async () => setSetup(await api.deviceSetup()), []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);
  if (!setup) return <ErrorText error={error} />;
  return (
    <>
      <RoomsCard setup={setup} reload={reload} />
      <DevicesCard setup={setup} reload={reload} />
      <SuggestionsCard setup={setup} reload={reload} />
    </>
  );
}
