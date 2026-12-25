import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type User, type UserInput, type View } from '../api';
import { ErrorText } from '../errors';
import { useTask } from '../task';
import { MIN_PASSWORD_LENGTH } from './AccountForm';

const EMPTY: UserInput = { username: '', role: 'user', grants: [] };
const RIGHTS = ['none', 'view', 'operate'] as const;
type Right = (typeof RIGHTS)[number];

export function UsersCard({ username }: { username: string }) {
  const { t } = useTranslation();
  const [users, setUsers] = useState<User[] | null>(null);
  const [views, setViews] = useState<View[]>([]);
  const [editing, setEditing] = useState<User | 'new' | null>(null);
  const [form, setForm] = useState<UserInput>(EMPTY);
  const [password, setPassword] = useState('');
  const [isShort, setShort] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const { busy, error, run } = useTask();
  const isOwn = editing !== null && editing !== 'new' && editing.username === username;

  const reload = useCallback(async () => {
    const [all, known] = await Promise.all([api.users(), api.views()]);
    setViews(known);
    setUsers(all);
  }, []);
  useEffect(() => {
    void run(reload);
  }, [run, reload]);

  function edit(user: User | 'new' | null) {
    setEditing(user);
    setPassword('');
    setShort(false);
    setDeleting(false);
    if (user === 'new') setForm(EMPTY);
    else if (user) setForm({ username: user.username, role: user.role, grants: user.grants });
  }

  function change(work: () => Promise<unknown>) {
    void run(async () => {
      await work();
      edit(null);
      await reload();
    });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const short = (editing === 'new' || password !== '') && password.length < MIN_PASSWORD_LENGTH;
    setShort(short);
    if (short || editing === null) return;
    const input = password ? { ...form, password } : form;
    change(() => (editing === 'new' ? api.addUser(input) : api.changeUser(editing.id, input)));
  }

  const rightFor = (view: View): Right => {
    const grant = form.grants.find((item) => item.view_id === view.id);
    return !grant ? 'none' : grant.operate ? 'operate' : 'view';
  };
  function setRight(view: View, right: Right) {
    const others = form.grants.filter((item) => item.view_id !== view.id);
    const grant = { view_id: view.id, operate: right === 'operate' };
    setForm({ ...form, grants: right === 'none' ? others : [...others, grant] });
  }

  function describe(user: User) {
    if (user.role === 'admin') return t('users.roles.admin');
    const names = views
      .filter((view) => user.grants.some((grant) => grant.view_id === view.id))
      .map((view) => view.name);
    return names.join(', ') || t('users.noView');
  }

  if (!users) return <ErrorText error={error} />;
  return (
    <section className="card wide" aria-labelledby="users-title">
      <h2 id="users-title">{t('users.title')}</h2>
      <p>{t('users.intro')}</p>
      {editing === null ? (
        <div className="actions">
          <button type="button" onClick={() => edit('new')}>
            {t('users.add')}
          </button>
        </div>
      ) : (
        <form className="fields" onSubmit={submit} autoComplete="off">
          <label>
            {t('field.username')}
            <input
              required
              maxLength={64}
              autoCapitalize="none"
              autoComplete="off"
              value={form.username}
              onChange={(event) => setForm({ ...form, username: event.target.value })}
            />
          </label>
          <label>
            {t(editing === 'new' ? 'field.password' : 'users.newPassword')}
            <input
              type="password"
              required={editing === 'new'}
              maxLength={256}
              autoComplete="new-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
          <p className="hint">
            {t('field.passwordHint', { count: MIN_PASSWORD_LENGTH })}
            {editing !== 'new' && ` ${t('users.passwordKept')}`}
          </p>
          <label>
            {t('users.role')}
            <select
              value={form.role}
              disabled={isOwn}
              onChange={(event) =>
                setForm({ ...form, role: event.target.value as UserInput['role'] })
              }
            >
              <option value="user">{t('users.roles.user')}</option>
              <option value="admin">{t('users.roles.admin')}</option>
            </select>
          </label>
          {form.role === 'admin' ? (
            <p className="hint">{t('users.adminHint')}</p>
          ) : (
            <fieldset>
              <legend>{t('users.rights')}</legend>
              {views.length === 0 && (
                <p>
                  {t('users.noViews')} <a href="#/verwaltung/ansichten">{t('users.toViews')}</a>
                </p>
              )}
              {views.map((view) => (
                <label key={view.id} className="setting">
                  {view.name}
                  <select
                    value={rightFor(view)}
                    onChange={(event) => setRight(view, event.target.value as Right)}
                  >
                    {RIGHTS.map((right) => (
                      <option key={right} value={right}>
                        {t(`users.right.${right}`)}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </fieldset>
          )}
          {isShort && (
            <p className="error" role="alert">
              {t('error.password_short', { count: MIN_PASSWORD_LENGTH })}
            </p>
          )}
          {editing !== 'new' && editing.two_factor && (
            <div className="actions">
              <span>{t('users.twoFactorOn')}</span>
              {!isOwn && (
                <button
                  type="button"
                  className="quiet"
                  disabled={busy}
                  onClick={() => change(() => api.resetTwoFactor(editing.id))}
                >
                  {t('users.twoFactorReset')}
                </button>
              )}
            </div>
          )}
          {deleting && editing !== 'new' ? (
            <div className="notice">
              <p>{t('users.deleteAsk', { name: editing.username })}</p>
              <div className="actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => change(() => api.deleteUser(editing.id))}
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
              <button type="button" className="quiet" onClick={() => edit(null)}>
                {t('common.cancel')}
              </button>
              {editing !== 'new' && !isOwn && (
                <button type="button" className="quiet danger" onClick={() => setDeleting(true)}>
                  {t('users.delete')}
                </button>
              )}
            </div>
          )}
        </form>
      )}
      <ErrorText error={error} />
      <ul className="datapoints">
        {users.map((user) => (
          <li key={user.id}>
            <button type="button" className="quiet name" onClick={() => edit(user)}>
              {user.username}
              <span className="hint">{describe(user)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
