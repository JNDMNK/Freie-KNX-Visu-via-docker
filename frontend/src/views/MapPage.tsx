import { useTranslation } from 'react-i18next';
import type { Home, Plan } from '../api';
import { roomLink } from '../plans';
import { PlanStage } from './PlanStage';
import { PlanSymbols } from './PlanSymbols';

export function MapPage({ home, plan }: { home: Home; plan: Plan | undefined }) {
  const { t } = useTranslation();
  if (!plan) {
    return (
      <main className="home">
        <p>{t('map.empty')}</p>
      </main>
    );
  }
  const space = home.spaces.find((item) => item.id === plan.space_id);
  return (
    <main className="map">
      <div className="map-bar">
        {home.plans.length > 1 && (
          <nav aria-label={t('map.plans')}>
            {home.plans.map((item) => (
              <a
                key={item.id}
                href={`#/karte/${item.id}`}
                aria-current={item === plan ? 'page' : undefined}
              >
                {item.name}
              </a>
            ))}
          </nav>
        )}
        {space && (
          <a className="map-room" href={roomLink(home.spaces, space.id)}>
            {t('map.openRoom', { name: space.name })}
          </a>
        )}
      </div>
      <PlanStage plan={plan}>
        {(planWidth) => <PlanSymbols plan={plan} home={home} planWidth={planWidth} />}
      </PlanStage>
    </main>
  );
}
