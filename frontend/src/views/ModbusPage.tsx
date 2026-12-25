import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  api,
  MODBUS_KINDS,
  type ModbusConnection,
  type ModbusConnectionInput,
  type ModbusRegister,
  type ModbusRegisterInput,
  REGISTER_TYPES,
} from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { type ListedRegister, readAddressList, searchList } from '../registers';
import { useTask } from '../task';
import { Status } from './DatapointList';
import { FoundDevices } from './FoundDevices';

const REFRESH_MS = 5000;
const SHOWN = 20;
const NEW_CONNECTION: ModbusConnectionInput = {
  name: '',
  kind: 'sunspec',
  host: '',
  port: 502,
  unit: 1,
};

export function ModbusPage() {
  const { t } = useTranslation();
  const [connections, setConnections] = useState<ModbusConnection[]>([]);
  const load = useCallback(async () => setConnections(await api.modbus()), []);
  return (
    <>
      <ConnectionsCard connections={connections} load={load} />
      {connections.some((connection) => connection.kind !== 'other') && (
        <FoundDevices
          texts="modbusSearch"
          search={async () =>
            (await api.searchModbus()).map((device) => {
              const [name, number] = device.name.split(':');
              return {
                ...device,
                name: t(`modbusValue.${name}`, {
                  number: number ?? '',
                  device: device.area,
                }).trim(),
              };
            })
          }
          take={async (chosen) => void (await api.takeModbus(chosen))}
        />
      )}
      {connections.length > 0 && <RegistersCard connections={connections} />}
    </>
  );
}

function ConnectionsCard({
  connections,
  load,
}: {
  connections: ModbusConnection[];
  load: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<ModbusConnection | 'new' | null>(null);
  const { busy, error, run } = useTask();
  useEffect(() => {
    void run(load);
    // Whether each device answers.
    const timer = setInterval(() => void load().catch(() => {}), REFRESH_MS);
    return () => clearInterval(timer);
  }, [run, load]);
  const close = async () => {
    setEditing(null);
    await load();
  };
  return (
    <section className="card" aria-labelledby="modbus-title">
      <h2 id="modbus-title">{t('modbus.title')}</h2>
      <p>{t('modbus.intro')}</p>
      <ul className="datapoints">
        {connections.map((connection) => (
          <li key={connection.id}>
            <div className="grow">
              <span>{connection.name}</span>
              <button
                type="button"
                className="quiet address"
                aria-label={t('modbus.change', { name: connection.name })}
                onClick={() => setEditing(connection)}
              >
                {connection.host}
              </button>
            </div>
            <ConnectionState connection={connection} />
          </li>
        ))}
      </ul>
      {editing === null ? (
        <div className="actions">
          <button type="button" onClick={() => setEditing('new')}>
            {t('modbus.add')}
          </button>
        </div>
      ) : (
        <ConnectionForm
          key={editing === 'new' ? 'new' : editing.id}
          connection={editing === 'new' ? null : editing}
          busy={busy}
          run={run}
          onSave={async (input) => {
            if (editing === 'new') await api.addModbus(input);
            else await api.changeModbus(editing.id, input);
            await close();
          }}
          onDelete={async () => {
            if (editing !== 'new') await api.deleteModbus(editing.id);
            await close();
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      <ErrorText error={error} />
    </section>
  );
}

function ConnectionState({ connection }: { connection: ModbusConnection }) {
  const { t } = useTranslation();
  const { connected, problem } = connection;
  const state = connected === null ? 'connecting' : connected ? 'connected' : 'disconnected';
  return (
    <div className={`connection ${state}`}>
      {t(`modbus.state.${state}`)}
      {problem && <p>{t(`error.${problem}`, { defaultValue: t('error.modbus_failed') })}</p>}
    </div>
  );
}

function ConnectionForm({
  connection,
  busy,
  run,
  onSave,
  onDelete,
  onCancel,
}: {
  connection: ModbusConnection | null;
  busy: boolean;
  run: (work: () => Promise<void>) => Promise<void>;
  onSave: (input: ModbusConnectionInput) => Promise<void>;
  onDelete: () => Promise<void>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [form, setForm] = useState<ModbusConnectionInput>(() => {
    if (!connection) return NEW_CONNECTION;
    const { name, kind, host, port, unit } = connection;
    return { name, kind, host, port, unit };
  });
  const [values, setValues] = useState<number | null>(null);
  const change = (changes: Partial<ModbusConnectionInput>) => {
    setForm((current) => ({ ...current, ...changes }));
    setValues(null);
  };
  return (
    <form
      className="fields"
      onSubmit={(event) => {
        event.preventDefault();
        void run(() => onSave(form));
      }}
    >
      <label>
        {t('modbus.kind')}
        <select
          value={form.kind}
          onChange={(event) =>
            change({ kind: event.target.value as ModbusConnectionInput['kind'] })
          }
        >
          {MODBUS_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {t(`modbus.kinds.${kind}`)}
            </option>
          ))}
        </select>
        <span className="hint">{t(`modbus.kindHint.${form.kind}`)}</span>
      </label>
      <label>
        {t('modbus.name')}
        <input
          required
          autoComplete="off"
          maxLength={100}
          placeholder={t(`modbus.nameExample.${form.kind}`)}
          value={form.name}
          onChange={(event) => change({ name: event.target.value })}
        />
      </label>
      <label>
        {t('modbus.host')}
        <input
          required
          autoComplete="off"
          maxLength={253}
          placeholder="192.168.1.70"
          value={form.host}
          onChange={(event) => change({ host: event.target.value })}
        />
      </label>
      <div className="pair">
        <label>
          {t('modbus.port')}
          <input
            type="number"
            required
            min={1}
            max={65535}
            value={form.port}
            onChange={(event) => change({ port: Number(event.target.value) })}
          />
        </label>
        <label>
          {t('modbus.unit')}
          <input
            type="number"
            required
            min={0}
            max={255}
            value={form.unit}
            onChange={(event) => change({ unit: Number(event.target.value) })}
          />
        </label>
      </div>
      {values !== null && (
        <p role="status">
          ✓ {form.kind === 'other' ? t('modbus.testOk') : t('modbus.testValues', { count: values })}
        </p>
      )}
      <div className="actions">
        <button
          type="button"
          disabled={busy || !form.host || !form.name}
          onClick={() => {
            setValues(null);
            void run(async () => setValues(await api.testModbus(form)));
          }}
        >
          {t(busy ? 'knx.working' : 'knx.test')}
        </button>
        <button type="submit" disabled={busy}>
          {t('datapoints.save')}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          {t('datapoints.cancel')}
        </button>
        {connection && (
          <button
            type="button"
            className="quiet danger"
            disabled={busy}
            onClick={() => void run(onDelete)}
          >
            {t('datapoints.delete')}
          </button>
        )}
      </div>
    </form>
  );
}

function RegistersCard({ connections }: { connections: ModbusConnection[] }) {
  const { t } = useTranslation();
  const { datapoints } = useLive();
  const [stored, setStored] = useState<ModbusRegister[]>([]);
  const [editing, setEditing] = useState<ModbusRegister | 'new' | null>(null);
  const [list, setList] = useState<ListedRegister[]>([]);
  const { busy, error, run } = useTask();
  const load = useCallback(async () => setStored(await api.modbusRegisters()), []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: registers go with their device
  useEffect(() => {
    void run(load);
  }, [run, load, connections.length]);
  const live = new Map(datapoints.map((point) => [point.id, point]));
  const names = new Map(connections.map((connection) => [connection.id, connection.name]));
  const close = async () => {
    setEditing(null);
    await load();
  };
  return (
    <section className="card wide" aria-labelledby="registers-title">
      <h2 id="registers-title">{t('registers.title')}</h2>
      <p>{t('registers.intro')}</p>
      {editing === null ? (
        <div className="actions">
          <button type="button" onClick={() => setEditing('new')}>
            {t('registers.add')}
          </button>
        </div>
      ) : (
        <RegisterForm
          key={editing === 'new' ? 'new' : editing.id}
          register={editing === 'new' ? null : editing}
          connections={connections}
          list={list}
          onList={setList}
          busy={busy}
          onCancel={() => setEditing(null)}
          onSave={(input) =>
            void run(async () => {
              if (editing === 'new') await api.addModbusRegister(input);
              else await api.changeModbusRegister(editing.id, input);
              await close();
            })
          }
          onDelete={() =>
            void run(async () => {
              if (editing !== 'new') await api.deleteModbusRegister(editing.id);
              await close();
            })
          }
        />
      )}
      <ErrorText error={error} />
      <ul className="datapoints">
        {stored.map((register) => {
          const current = live.get(register.id);
          return (
            <li key={register.id}>
              <div className="grow">
                <span id={`point-${register.id}`}>{register.name}</span>
                <button
                  type="button"
                  className="quiet address"
                  onClick={() => setEditing(register)}
                >
                  {names.get(register.device)} · {register.register_number}
                </button>
              </div>
              {current && <Status point={current} />}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

interface RegisterFormProps {
  register: ModbusRegister | null;
  connections: ModbusConnection[];
  list: ListedRegister[];
  onList: (list: ListedRegister[]) => void;
  busy: boolean;
  onSave: (input: ModbusRegisterInput) => void;
  onDelete: () => void;
  onCancel: () => void;
}

function RegisterForm({
  register,
  connections,
  list,
  onList,
  busy,
  onSave,
  onDelete,
  onCancel,
}: RegisterFormProps) {
  const { t } = useTranslation();
  const [form, setForm] = useState<ModbusRegisterInput>(() => {
    if (register) {
      const { id: _, ...input } = register;
      return input;
    }
    return {
      name: '',
      device: connections[0]?.id ?? '',
      unit: connections[0]?.unit ?? 1,
      function: 3,
      register_number: 0,
      type: 'float32',
      swapped: false,
      factor: 1,
      measure: '',
    };
  });
  const change = (changes: Partial<ModbusRegisterInput>) => setForm({ ...form, ...changes });
  return (
    <form
      className="fields"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(form);
      }}
    >
      <label>
        {t('registers.device')}
        <select
          value={form.device}
          onChange={(event) =>
            change({
              device: event.target.value,
              unit: connections.find(({ id }) => id === event.target.value)?.unit ?? 1,
            })
          }
        >
          {connections.map((connection) => (
            <option key={connection.id} value={connection.id}>
              {connection.name}
            </option>
          ))}
        </select>
      </label>
      <AddressList
        list={list}
        onList={onList}
        onChoose={(entry) =>
          change({
            register_number: entry.register,
            type: entry.type,
            name: form.name || entry.path.split('/').slice(-2).join(' '),
          })
        }
      />
      <label>
        {t('datapoints.name')}
        <input
          required
          autoComplete="off"
          maxLength={200}
          value={form.name}
          onChange={(event) => change({ name: event.target.value })}
        />
      </label>
      <div className="pair">
        <label>
          {t('registers.number')}
          <input
            type="number"
            required
            min={0}
            max={65535}
            value={form.register_number}
            onChange={(event) => change({ register_number: Number(event.target.value) })}
          />
        </label>
        <label>
          {t('registers.type')}
          <select
            value={form.type}
            onChange={(event) =>
              change({ type: event.target.value as ModbusRegisterInput['type'] })
            }
          >
            {REGISTER_TYPES.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>
        </label>
      </div>
      <span className="hint">{t('registers.numberHint')}</span>
      <div className="pair">
        <label>
          {t('registers.factor')}
          <input
            type="number"
            step="any"
            required
            value={form.factor}
            onChange={(event) => change({ factor: Number(event.target.value) })}
          />
        </label>
        <label>
          {t('mqttPoints.unit')}
          <input
            maxLength={16}
            placeholder="kWh"
            autoComplete="off"
            value={form.measure}
            onChange={(event) => change({ measure: event.target.value })}
          />
        </label>
      </div>
      <span className="hint">{t('registers.factorHint')}</span>
      <details>
        <summary>{t('registers.more')}</summary>
        <div className="fields">
          <label>
            {t('modbus.unit')}
            <input
              type="number"
              required
              min={0}
              max={255}
              value={form.unit}
              onChange={(event) => change({ unit: Number(event.target.value) })}
            />
          </label>
          <label>
            {t('registers.function')}
            <select
              value={form.function}
              onChange={(event) => change({ function: event.target.value === '4' ? 4 : 3 })}
            >
              <option value="3">{t('registers.functions.3')}</option>
              <option value="4">{t('registers.functions.4')}</option>
            </select>
          </label>
          <label className="switch">
            <input
              type="checkbox"
              checked={form.swapped}
              onChange={(event) => change({ swapped: event.target.checked })}
            />
            {t('registers.swapped')}
          </label>
        </div>
      </details>
      <div className="actions">
        <button type="submit" disabled={busy}>
          {t('datapoints.save')}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          {t('datapoints.cancel')}
        </button>
        {register && (
          <button type="button" className="quiet danger" disabled={busy} onClick={onDelete}>
            {t('datapoints.delete')}
          </button>
        )}
      </div>
    </form>
  );
}

/** Some meters hand out a list of their registers. It is read here and goes nowhere. */
function AddressList({
  list,
  onList,
  onChoose,
}: {
  list: ListedRegister[];
  onList: (list: ListedRegister[]) => void;
  onChoose: (entry: ListedRegister) => void;
}) {
  const { t } = useTranslation();
  const [search, setSearch] = useState('');
  const [empty, setEmpty] = useState(false);
  const matches = searchList(list, search);
  return (
    <details>
      <summary>{t('registers.list')}</summary>
      <div className="fields">
        <label>
          {t('registers.file')}
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={async (event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              const entries = readAddressList(await file.text());
              setEmpty(entries.length === 0);
              onList(entries);
            }}
          />
          <span className="hint">{t('registers.fileHint')}</span>
        </label>
        {empty && <p role="alert">{t('registers.fileEmpty')}</p>}
        {list.length > 0 && (
          <>
            <input
              type="search"
              aria-label={t('registers.search')}
              placeholder={t('registers.search')}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <ul className="datapoints">
              {matches.slice(0, SHOWN).map((entry) => (
                <li key={`${entry.register} ${entry.path}`}>
                  <button type="button" className="quiet address" onClick={() => onChoose(entry)}>
                    {entry.register} · {entry.path}
                  </button>
                </li>
              ))}
            </ul>
            {matches.length > SHOWN && (
              <p className="hint">{t('common.more', { count: matches.length - SHOWN })}</p>
            )}
          </>
        )}
      </div>
    </details>
  );
}
