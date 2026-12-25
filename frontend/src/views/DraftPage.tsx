import { useEffect, useState } from 'react';
import { type AdminPlan, api, type Home } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { MapPage } from './MapPage';

/** The map with the drafts instead of the published plans, for the preview in the editor. */
export function DraftPage({ home, id }: { home: Home; id: number }) {
  const [plans, setPlans] = useState<AdminPlan[] | null>(null);
  const { error, run } = useTask();
  useEffect(() => {
    void run(async () => setPlans(await api.plans()));
  }, [run]);
  if (!plans) return <main className="home">{error ? <ErrorText error={error} /> : null}</main>;
  return <MapPage home={{ ...home, plans }} plan={plans.find((plan) => plan.id === id)} />;
}
