import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Panel, type PanelInput, type View } from '../api';
import { ErrorText } from '../errors';
import { formatDate } from '../i18n';
import { panelAddress } from '../panel-address';
import { useTask } from '../task';

type Question = 'delete' | 'renew';

export function PanelsCard() {
  const { t } = useTranslation();
  const [data, setData] = useState<{ panels: Panel[]; views: View[] } | null>(null);
  const [editing, setEditing] = useState<{ id: number | null; input: PanelInput } | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);
  const [fresh, setFresh] = useState<{ name: string; address: string } | null>(null);
  const { busy, error, run } = useTask();

  const reload = useCallback(async () => {
    const [panels, views] = await Promise.all([api.panels(), api.views()]);
    setData({ panels, views });
  }, []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);

  function edit(next: typeof editing) {
    setEditing(next);
    setQuestion(null);
    setFresh(null);
  }

  function change(work: () => Promise<unknown>) {
    void run(async () => {
      await work();
      setEditing(null);
      setQuestion(null);
      await reload();
    });
  }

  async function withAddress(work: Promise<Panel & { key: string }>) {
    const { name, key } = await work;
    setFresh({ name, address: panelAddress(`/panel/p/${key}`) });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    const { id, input } = editing;
    change(() => (id === null ? withAddress(api.addPanel(input)) : api.changePanel(id, input)));
  }

  if (!data) return <ErrorText error={error} />;
  const { panels, views } = data;
  const [firstView] = views;
  const set = (more: Partial<PanelInput>) =>
    editing && setEditing({ ...editing, input: { ...editing.input, ...more } });
  return (
    <section className="card wide" aria-labelledby="panels-title">
      <h2 id="panels-title">{t('panels.title')}</h2>
      <p>{t('panels.intro')}</p>
      <p className="hint">{t('panels.local')}</p>
      {fresh && <FreshAddress {...fresh} onClose={() => setFresh(null)} />}
      {!editing && !firstView && (
        <p>
          {t('panels.noViews')} <a href="#/verwaltung/ansichten">{t('panels.toViews')}</a>
        </p>
      )}
      {!editing && firstView && (
        <div className="actions">
          <button
            type="button"
            onClick={() =>
              edit({ id: null, input: { name: '', view_id: firstView.id, operate: true } })
            }
          >
            {t('panels.add')}
          </button>
        </div>
      )}
      {editing && (
        <form className="fields" onSubmit={submit}>
          <label>
            {t('panels.name')}
            <input
              required
              maxLength={200}
              value={editing.input.name}
              onChange={(event) => set({ name: event.target.value })}
            />
          </label>
          <label>
            {t('panels.view')}
            <select
              value={editing.input.view_id}
              onChange={(event) => set({ view_id: Number(event.target.value) })}
            >
              {views.map((view) => (
                <option key={view.id} value={view.id}>
                  {view.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('panels.right')}
            <select
              value={editing.input.operate ? 'operate' : 'look'}
              onChange={(event) => set({ operate: event.target.value === 'operate' })}
            >
              <option value="operate">{t('panels.operate')}</option>
              <option value="look">{t('panels.look')}</option>
            </select>
          </label>
          {question && editing.id !== null ? (
            <div className="notice">
              <p>{t(`panels.${question}Ask`, { name: editing.input.name })}</p>
              <div className="actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    const id = editing.id as number;
                    change(() =>
                      question === 'delete'
                        ? api.deletePanel(id)
                        : withAddress(api.renewPanelKey(id)),
                    );
                  }}
                >
                  {t(question === 'delete' ? 'common.delete' : 'panels.renew')}
                </button>
                <button type="button" className="quiet" onClick={() => setQuestion(null)}>
                  {t('common.cancel')}
                </button>
              </div>
            </div>
          ) : (
            <div className="actions">
              <button type="submit" disabled={busy}>
                {t('common.save')}
              </button>
              <button type="button" className="quiet" onClick={() => edit(null)}>
                {t('common.cancel')}
              </button>
              {editing.id !== null && (
                <>
                  <button type="button" className="quiet" onClick={() => setQuestion('renew')}>
                    {t('panels.renew')}
                  </button>
                  <button
                    type="button"
                    className="quiet danger"
                    onClick={() => setQuestion('delete')}
                  >
                    {t('panels.delete')}
                  </button>
                </>
              )}
            </div>
          )}
        </form>
      )}
      <ErrorText error={error} />
      <ul className="datapoints">
        {panels.map(({ id, last_seen_at, ...input }) => (
          <li key={id}>
            <button type="button" className="quiet name" onClick={() => edit({ id, input })}>
              {input.name}
              <span className="hint">
                {[
                  views.find((view) => view.id === input.view_id)?.name,
                  t(input.operate ? 'panels.operate' : 'panels.look'),
                  last_seen_at
                    ? t('panels.seen', { date: formatDate(last_seen_at) })
                    : t('panels.never'),
                ].join(' · ')}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

interface FreshProps {
  name: string;
  address: string;
  onClose: () => void;
}

function FreshAddress({ name, address, onClose }: FreshProps) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <div className="notice" role="status">
      <label>
        {t('panels.address', { name })}
        <input readOnly value={address} onFocus={(event) => event.target.select()} />
      </label>
      <p>{t('panels.once')}</p>
      {window.location.protocol !== 'http:' && <p>{t('panels.replaceIp')}</p>}
      <div className="actions">
        {/* Browsers offer the clipboard only over HTTPS. Otherwise the field can be marked. */}
        {window.isSecureContext && (
          <button
            type="button"
            onClick={() => void navigator.clipboard.writeText(address).then(() => setCopied(true))}
          >
            {t(copied ? 'panels.copied' : 'panels.copy')}
          </button>
        )}
        <button type="button" className="quiet" onClick={onClose}>
          {t('panels.done')}
        </button>
      </div>
    </div>
  );
}
