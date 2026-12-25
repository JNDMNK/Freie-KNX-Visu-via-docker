import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Guide } from '../api';
import { useLive } from '../live';

type Done = Exclude<keyof Guide, 'active'>;

/** In the order of the work. Optional steps can be left out. */
const STEPS: { name: Done; tab: string; optional: boolean }[] = [
  { name: 'connection', tab: 'knx', optional: false },
  { name: 'datapoints', tab: 'knx', optional: false },
  { name: 'devices', tab: 'raeume', optional: false },
  { name: 'plans', tab: 'grundrisse', optional: true },
  { name: 'users', tab: 'ansichten', optional: true },
  { name: 'access', tab: 'zugriff', optional: true },
];

export function useGuide(tab: string) {
  const { generation, drivers } = useLive();
  const [guide, setGuide] = useState<Guide | null>(null);
  const reload = useCallback(
    () => api.guide().then(setGuide, () => undefined), // only a help, so nothing to complain about
    [],
  );
  // biome-ignore lint/correctness/useExhaustiveDependencies: each of them can mean another step is done
  useEffect(() => {
    void reload();
  }, [reload, tab, generation, drivers]);
  return { guide, reload };
}

/** The assistant: what to do next, and where. */
export function GuideCard({ guide, reload }: { guide: Guide; reload: () => Promise<void> }) {
  const { t } = useTranslation();
  const { drivers } = useLive();
  const next = STEPS.find((step) => !guide[step.name]);
  const isReady = STEPS.every((step) => step.optional || guide[step.name]);
  return (
    <section className="card wide" aria-labelledby="guide-title">
      <h2 id="guide-title">{t('guide.title')}</h2>
      <p>{t(isReady ? 'guide.ready' : 'guide.intro')}</p>
      <ol className="steps">
        <li className="done">
          <Step title={t('guide.account.title')} text={t('guide.account.text')} isDone />
        </li>
        {STEPS.map((step) => (
          <li
            key={step.name}
            className={guide[step.name] ? 'done' : undefined}
            aria-current={step === next ? 'step' : undefined}
          >
            <Step
              title={
                t(`guide.${step.name}.title`) + (step.optional ? ` (${t('guide.optional')})` : '')
              }
              text={t(`guide.${step.name}.text`)}
              isDone={guide[step.name]}
            />
            {step.name === 'connection' && guide.connection && (
              <p className="hint">
                {drivers
                  .map((driver) => t(`live.driver.${driver.state}`, { name: driver.name }))
                  .join(' ')}
              </p>
            )}
            <a
              className={step === next ? 'button main' : 'button'}
              href={`#/verwaltung/${step.tab}`}
            >
              {t(guide[step.name] ? 'guide.open' : 'guide.start')}
            </a>
          </li>
        ))}
      </ol>
      {guide.active && isReady && (
        <div className="actions">
          <button type="button" onClick={() => void api.endGuide().then(reload)}>
            {t('guide.finish')}
          </button>
        </div>
      )}
      <p className="hint">{t('guide.simulator')}</p>
    </section>
  );
}

function Step({ title, text, isDone }: { title: string; text: string; isDone: boolean }) {
  const { t } = useTranslation();
  return (
    <div>
      <strong>{title}</strong>
      {isDone && <span className="hint"> · {t('guide.done')}</span>}
      <p>{text}</p>
    </div>
  );
}

/** On the other pages, until the assistant has been ended. */
export function GuideBar({ guide }: { guide: Guide }) {
  const { t } = useTranslation();
  const next = STEPS.find((step) => !guide[step.name]);
  return (
    <p className="notice guide-bar">
      <span>
        {next ? t('guide.next', { title: t(`guide.${next.name}.title`) }) : t('guide.allDone')}
      </span>
      <a href="#/verwaltung/einrichtung">{t('guide.all')}</a>
    </p>
  );
}
