import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  type AdminPlan,
  api,
  CLASSES,
  type DeviceSetup,
  PARTS,
  type ScreenClass,
  type ScreenSettings,
  type View,
  type ViewInput,
  type ViewSettings,
} from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { hasDevice, hasSpace, newView, setDevice, toggled, toggleSpace } from '../view-content';
import { MoveButtons, tree } from './RoomsCard';
import { ScreenPreview } from './ScreenPreview';

interface Data {
  setup: DeviceSetup;
  plans: AdminPlan[];
  views: View[];
}

export function ViewsCard() {
  const { t } = useTranslation();
  const [data, setData] = useState<Data | null>(null);
  const [editing, setEditing] = useState<{ id: number | null; input: ViewInput } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [preview, setPreview] = useState<{ id: number; screen: ScreenClass } | null>(null);
  const { busy, error, run } = useTask();

  const reload = useCallback(async () => {
    const [setup, plans, views] = await Promise.all([api.deviceSetup(), api.plans(), api.views()]);
    setData({ setup, plans, views });
  }, []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);

  function change(work: () => Promise<unknown>) {
    void run(async () => {
      await work();
      setEditing(null);
      setDeleting(false);
      await reload();
    });
  }

  const save = ({ id, input }: NonNullable<typeof editing>) =>
    id === null ? api.addView(input) : api.changeView(id, input);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (editing) change(() => save(editing));
  }

  /** The preview is the real page, so it needs the saved view. */
  function saveAndShow(screen: ScreenClass) {
    if (!editing) return;
    void run(async () => {
      const { id, ...input } = await save(editing);
      setEditing({ id, input });
      await reload();
      setPreview({ id, screen });
    });
  }

  if (!data) return <ErrorText error={error} />;
  const { setup, plans, views } = data;
  return (
    <section className="card wide" aria-labelledby="views-title">
      <h2 id="views-title">{t('viewSetup.title')}</h2>
      <p>{t('viewSetup.intro')}</p>
      {editing ? (
        <form className="view-form" onSubmit={submit}>
          <ViewFields
            input={editing.input}
            onChange={(input) => setEditing({ ...editing, input })}
            setup={setup}
            plans={plans}
            busy={busy}
            onPreview={saveAndShow}
          />
          {deleting && editing.id !== null ? (
            <div className="notice">
              <p>{t('viewSetup.deleteAsk', { name: editing.input.name })}</p>
              <div className="actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => change(() => api.deleteView(editing.id as number))}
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
              {editing.id !== null && (
                <button type="button" className="quiet danger" onClick={() => setDeleting(true)}>
                  {t('viewSetup.delete')}
                </button>
              )}
            </div>
          )}
        </form>
      ) : (
        <div className="actions">
          <button type="button" onClick={() => setEditing({ id: null, input: newView() })}>
            {t('viewSetup.add')}
          </button>
        </div>
      )}
      <ErrorText error={error} />
      {!editing && (
        <ul className="datapoints">
          {views.map(({ id, ...input }) => (
            <li key={id}>
              <button
                type="button"
                className="quiet name"
                onClick={() => {
                  setDeleting(false);
                  setEditing({ id, input });
                }}
              >
                {input.name}
              </button>
              <button
                type="button"
                className="quiet"
                onClick={() => setPreview({ id, screen: 'phone' })}
              >
                {t('preview.title')}
                <span className="unseen"> {input.name}</span>
              </button>
              <MoveButtons
                items={views}
                item={{ id, name: input.name }}
                onMove={(ids) => change(() => api.orderViews(ids))}
              />
            </li>
          ))}
        </ul>
      )}
      {preview && (
        <ScreenPreview
          page="/"
          view={preview.id}
          first={preview.screen}
          hint={t('viewSetup.previewHint')}
          onClose={() => setPreview(null)}
        />
      )}
    </section>
  );
}

interface FieldsProps {
  input: ViewInput;
  onChange: (input: ViewInput) => void;
  setup: DeviceSetup;
  plans: AdminPlan[];
  busy: boolean;
  onPreview: (screen: ScreenClass) => void;
}

function ViewFields({ input, onChange, setup, plans, busy, onPreview }: FieldsProps) {
  const { t } = useTranslation();
  const [screen, setScreen] = useState<ScreenClass>('pc');
  const { settings } = input;
  const set = (change: Partial<ViewSettings>) =>
    onChange({ ...input, settings: { ...settings, ...change } });

  return (
    <>
      <div className="fields">
        <label>
          {t('viewSetup.name')}
          <input
            required
            maxLength={200}
            value={input.name}
            onChange={(event) => onChange({ ...input, name: event.target.value })}
          />
        </label>
        <label>
          {t('viewSetup.mode')}
          <select
            value={settings.mode}
            onChange={(event) => set({ mode: event.target.value as ViewSettings['mode'] })}
          >
            {(['both', 'rooms', 'map'] as const).map((mode) => (
              <option key={mode} value={mode}>
                {t(`viewSetup.modes.${mode}`)}
              </option>
            ))}
          </select>
        </label>
        {settings.mode === 'both' && (
          <label>
            {t('viewSetup.start')}
            <select
              value={settings.start}
              onChange={(event) => set({ start: event.target.value as ViewSettings['start'] })}
            >
              <option value="raeume">{t('home.rooms')}</option>
              <option value="karte">{t('home.map')}</option>
            </select>
            <span className="hint">{t('viewSetup.startHint')}</span>
          </label>
        )}
      </div>
      <Content input={input} onChange={onChange} setup={setup} plans={plans} />
      <fieldset>
        <legend>{t('viewSetup.screens')}</legend>
        <div className="views">
          {CLASSES.map((name) => (
            <button
              key={name}
              type="button"
              className="quiet"
              aria-pressed={screen === name}
              onClick={() => setScreen(name)}
            >
              {t(`viewSetup.screen.${name}`)}
            </button>
          ))}
        </div>
        <ScreenFields
          key={screen}
          screen={screen}
          input={input}
          setup={setup}
          plans={plans}
          onChange={(change) => set({ [screen]: { ...settings[screen], ...change } })}
        />
        <div className="actions">
          <button
            type="button"
            className="quiet"
            disabled={busy || !input.name.trim()}
            onClick={() => onPreview(screen)}
          >
            {t('viewSetup.saveAndShow')}
          </button>
        </div>
      </fieldset>
    </>
  );
}

function Content({
  input,
  onChange,
  setup,
  plans,
}: Pick<FieldsProps, 'input' | 'onChange' | 'setup' | 'plans'>) {
  const { t } = useTranslation();
  const { spaces, devices } = setup;

  function deviceList(spaceId: number | null) {
    const inside = devices.filter((device) => device.space_id === spaceId);
    if (inside.length === 0) return null;
    const count = inside.filter((device) => hasDevice(input, spaces, device)).length;
    return (
      <details>
        <summary>{t('viewSetup.devices', { count, all: inside.length })}</summary>
        {inside.map((device) => (
          <label key={device.id} className="switch">
            <input
              type="checkbox"
              checked={hasDevice(input, spaces, device)}
              onChange={(event) => onChange(setDevice(input, spaces, device, event.target.checked))}
            />
            {device.name}
          </label>
        ))}
      </details>
    );
  }

  const homeless = deviceList(null);
  return (
    <>
      <fieldset>
        <legend>{t('viewSetup.spaces')}</legend>
        <p className="hint">{t('viewSetup.spacesHint')}</p>
        <ul className="space-choice">
          {tree(spaces).map(({ space, depth }) => (
            <li key={space.id} style={{ marginInlineStart: `${depth * 1.5}rem` }}>
              <label className="switch">
                <input
                  type="checkbox"
                  checked={hasSpace(input, spaces, space.id)}
                  disabled={hasSpace(input, spaces, space.parent_id)}
                  onChange={() => onChange(toggleSpace(input, spaces, devices, space.id))}
                />
                {space.name}
                {space.hidden && ` (${t('rooms.isHidden')})`}
              </label>
              {deviceList(space.id)}
            </li>
          ))}
          {homeless && (
            <li>
              {t('home.noRoom')}
              {homeless}
            </li>
          )}
        </ul>
      </fieldset>
      {plans.length > 0 && (
        <fieldset>
          <legend>{t('viewSetup.plans')}</legend>
          <p className="hint">{t('viewSetup.plansHint')}</p>
          {plans.map((plan) => (
            <label key={plan.id} className="switch">
              <input
                type="checkbox"
                checked={input.plans.includes(plan.id)}
                onChange={() => onChange({ ...input, plans: toggled(input.plans, plan.id) })}
              />
              {plan.name}
              {!plan.published && ` (${t('plans.draft')})`}
            </label>
          ))}
        </fieldset>
      )}
    </>
  );
}

interface ScreenProps extends Pick<FieldsProps, 'input' | 'setup' | 'plans'> {
  screen: ScreenClass;
  onChange: (change: Partial<ScreenSettings>) => void;
}

function ScreenFields({ screen, input, setup, plans, onChange }: ScreenProps) {
  const { t } = useTranslation();
  const { mode } = input.settings;
  const settings = input.settings[screen];
  const rooms = setup.spaces.filter((space) => hasSpace(input, setup.spaces, space.id));
  const maps = plans.filter((plan) => input.plans.includes(plan.id));
  return (
    <div className="fields">
      <label>
        {t('viewSetup.screenStart')}
        <select
          value={settings.start ?? ''}
          onChange={(event) => onChange({ start: event.target.value || null })}
        >
          <option value="">{t('viewSetup.startAsView')}</option>
          {mode !== 'map' && (
            <optgroup label={t('home.rooms')}>
              <option value="raeume">{t('home.start')}</option>
              {setup.devices.some((device) => device.category === 'scene') && (
                <option value="szenen">{t('home.scenes')}</option>
              )}
              {rooms.map((space) => (
                <option key={space.id} value={`raum/${space.id}`}>
                  {space.name}
                </option>
              ))}
            </optgroup>
          )}
          {mode !== 'rooms' && maps.length > 0 && (
            <optgroup label={t('home.map')}>
              {maps.map((plan) => (
                <option key={plan.id} value={`karte/${plan.id}`}>
                  {plan.name}
                </option>
              ))}
            </optgroup>
          )}
        </select>
      </label>
      {mode !== 'map' && (
        <>
          <label>
            {t('viewSetup.tiles')}
            <select
              value={settings.tiles}
              onChange={(event) =>
                onChange({ tiles: event.target.value as ScreenSettings['tiles'] })
              }
            >
              {(['small', 'medium', 'large'] as const).map((size) => (
                <option key={size} value={size}>
                  {t(`viewSetup.tileSizes.${size}`)}
                </option>
              ))}
            </select>
          </label>
          <fieldset>
            <legend>{t('viewSetup.parts')}</legend>
            {PARTS.map((part) => (
              <label key={part} className="switch">
                <input
                  type="checkbox"
                  checked={!settings.hidden.includes(part)}
                  onChange={(event) =>
                    onChange({
                      hidden: event.target.checked
                        ? settings.hidden.filter((other) => other !== part)
                        : [...settings.hidden, part],
                    })
                  }
                />
                {t(`viewSetup.part.${part}`)}
              </label>
            ))}
            {screen === 'phone' && <p className="hint">{t('viewSetup.phoneHint')}</p>}
          </fieldset>
        </>
      )}
    </div>
  );
}
