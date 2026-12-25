import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { type AdminPlan, api, type DeviceSetup } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { PictureUpload } from './PictureUpload';
import { MoveButtons, SpaceOptions } from './RoomsCard';

interface Props {
  plans: AdminPlan[];
  setup: DeviceSetup;
  reload: () => Promise<void>;
}

export const planState = (plan: AdminPlan) =>
  !plan.published ? 'draft' : plan.changed ? 'changed' : 'published';

export function PlansCard({ plans, setup, reload }: Props) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<AdminPlan | null>(null);
  const [deleting, setDeleting] = useState(false);
  const { busy, error, run } = useTask();

  function change(work: () => Promise<unknown>) {
    void run(async () => {
      await work();
      setEditing(null);
      setDeleting(false);
      await reload();
    });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (editing) change(() => api.changePlan(editing.id, editing));
  }

  return (
    <section className="card wide" aria-labelledby="plans-title">
      <h2 id="plans-title">{t('plans.title')}</h2>
      <p>{t('plans.intro')}</p>
      {editing ? (
        <form className="fields" onSubmit={submit}>
          <label>
            {t('plans.name')}
            <input
              required
              maxLength={200}
              value={editing.name}
              onChange={(event) => setEditing({ ...editing, name: event.target.value })}
            />
          </label>
          <label>
            {t('plans.space')}
            <select
              value={editing.space_id ?? ''}
              onChange={(event) =>
                setEditing({ ...editing, space_id: Number(event.target.value) || null })
              }
            >
              <SpaceOptions spaces={setup.spaces} none={t('plans.noSpace')} />
            </select>
          </label>
          {deleting ? (
            <div className="notice">
              <p>{t('plans.deleteAsk', { name: editing.name })}</p>
              <div className="actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => change(() => api.deletePlan(editing.id))}
                >
                  {t('common.delete')}
                </button>
                <button type="button" className="quiet" onClick={() => setDeleting(false)}>
                  {t('common.cancel')}
                </button>
              </div>
            </div>
          ) : (
            <div className="actions">
              <button type="submit" disabled={busy}>
                {t('common.save')}
              </button>
              <button type="button" className="quiet" onClick={() => setEditing(null)}>
                {t('common.cancel')}
              </button>
              <button type="button" className="quiet danger" onClick={() => setDeleting(true)}>
                {t('plans.delete')}
              </button>
            </div>
          )}
        </form>
      ) : (
        <PictureUpload
          label={t('plans.upload')}
          onPicture={async (picture, name) => {
            const plan = await api.addPlan(name.slice(0, 200) || t('plans.title'), picture);
            await reload();
            setEditing(plan);
          }}
        />
      )}
      <ErrorText error={error} />
      <ul className="datapoints plans">
        {plans.map((plan) => (
          <li key={plan.id}>
            <img src={plan.image} alt="" />
            <span className="grow">
              <strong>{plan.name}</strong>
              <span className="hint">
                {[
                  setup.spaces.find((space) => space.id === plan.space_id)?.name,
                  t(`plans.${planState(plan)}`),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </span>
            <a className="button" href={`#/verwaltung/grundrisse/${plan.id}`}>
              {t('plans.edit')}
              <span className="unseen"> {plan.name}</span>
            </a>
            <button type="button" className="quiet" onClick={() => setEditing(plan)}>
              {t('plans.rename')}
            </button>
            <MoveButtons
              items={plans}
              item={plan}
              onMove={(ids) => change(() => api.orderPlans(ids))}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
