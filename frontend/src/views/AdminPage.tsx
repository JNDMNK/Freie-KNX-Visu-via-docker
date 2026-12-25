import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { type AdminPlan, api, type DeviceSetup } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { AccessCard } from './AccessCard';
import { DevicesCard } from './DevicesCard';
import { ImportCard } from './ImportCard';
import { KnxCard } from './KnxCard';
import { KnxDatapointsCard } from './KnxDatapointsCard';
import { MonitorCard } from './MonitorCard';
import { PanelsCard } from './PanelsCard';
import { PanelTestCard } from './PanelTestCard';
import { PlanEditor } from './PlanEditor';
import { PlansCard } from './PlansCard';
import { RoomsCard } from './RoomsCard';
import { SimulatorCard } from './SimulatorCard';
import { SuggestionsCard } from './SuggestionsCard';
import { UpdateCard } from './UpdateCard';
import { UsersCard } from './UsersCard';
import { ViewsCard } from './ViewsCard';

const TABS = [
  'knx',
  'raeume',
  'grundrisse',
  'ansichten',
  'benutzer',
  'panels',
  'zugriff',
  'simulator',
  'system',
] as const;

interface Props {
  tab?: string;
  item?: string;
  /** Who is signed in. */
  username: string;
}

export function AdminPage({ tab = 'knx', item, username }: Props) {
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
        {tab === 'grundrisse' && <PlanSetup id={item} />}
        {tab === 'ansichten' && <ViewsCard />}
        {tab === 'benutzer' && <UsersCard username={username} />}
        {tab === 'simulator' && <SimulatorCard />}
        {tab === 'panels' && (
          <>
            <PanelsCard />
            <PanelTestCard />
          </>
        )}
        {tab === 'zugriff' && <AccessCard />}
        {tab === 'system' && <UpdateCard />}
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

function PlanSetup({ id }: { id?: string }) {
  const [setup, setSetup] = useState<DeviceSetup | null>(null);
  const [plans, setPlans] = useState<AdminPlan[]>([]);
  const { error, run } = useTask();
  const reload = useCallback(async () => {
    const [devices, all] = await Promise.all([api.deviceSetup(), api.plans()]);
    setPlans(all);
    setSetup(devices);
  }, []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: the editor saved something meanwhile
  useEffect(() => {
    void run(reload);
  }, [run, reload, id]);
  if (!setup) return <ErrorText error={error} />;
  const plan = plans.find((candidate) => String(candidate.id) === id);
  if (plan) {
    return <PlanEditor key={plan.id} plan={plan} plans={plans} setup={setup} reload={reload} />;
  }
  return <PlansCard plans={plans} setup={setup} reload={reload} />;
}
