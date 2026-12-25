import { type FormEvent, type InputHTMLAttributes, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  api,
  type DeviceSetup,
  MQTT_TYPES,
  type MqttDatapoint,
  type MqttDatapointInput,
  type MqttFound,
  type MqttInput,
  type MqttSearch,
  type MqttTopic,
} from '../api';
import { ErrorText } from '../errors';
import { useLive } from '../live';
import { useTask } from '../task';
import { ConnectionStatus } from './ConnectionStatus';
import { Command, Status } from './DatapointList';
import { SpaceOptions } from './RoomsCard';

const SHOWN = 50;
const EMPTY: MqttDatapointInput = {
  name: '',
  topic: '',
  path: '',
  value_type: 'switch',
  unit: '',
  writable: false,
  on: 'ON',
  off: 'OFF',
  low: 0,
  high: 100,
  mired: false,
};

export function MqttPage() {
  const [topics, setTopics] = useState<MqttTopic[]>([]);
  const [taken, setTaken] = useState(0);
  const { drivers } = useLive();
  const driver = drivers.find((candidate) => candidate.type === 'mqtt');
  return (
    <>
      <ConnectionCard />
      {driver && <SearchCard onTopics={setTopics} onTaken={() => setTaken((count) => count + 1)} />}
      {driver && <PointsCard topics={topics} version={taken} />}
    </>
  );
}

function ConnectionCard() {
  const { t } = useTranslation();
  const { drivers } = useLive();
  const driver = drivers.find((candidate) => candidate.type === 'mqtt');
  const [form, setForm] = useState<MqttInput>({ host: '', port: 1883, tls: false, username: '' });
  const [hasPassword, setHasPassword] = useState(false);
  const [tested, setTested] = useState(false);
  const { busy, error, run } = useTask();
  useEffect(() => {
    void run(async () => {
      const status = await api.mqtt();
      if (status.settings) setForm(status.settings);
      setHasPassword(status.has_password);
    });
  }, [run]);

  function change(changes: Partial<MqttInput>) {
    setForm((current) => ({ ...current, ...changes }));
    setTested(false);
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const status = await api.saveMqtt(form);
      setHasPassword(status.has_password);
      if (status.settings) setForm(status.settings); // without the password
    });
  }

  return (
    <section className="card" aria-labelledby="mqtt-title">
      <h2 id="mqtt-title">{t('mqtt.title')}</h2>
      {driver ? <ConnectionStatus driver={driver} /> : <p>{t('mqtt.intro')}</p>}
      <form className="fields" onSubmit={save}>
        <label>
          {t('mqtt.host')}
          <input
            required
            autoComplete="off"
            placeholder="192.168.1.60"
            value={form.host}
            onChange={(event) => change({ host: event.target.value })}
          />
        </label>
        <label>
          {t('mqtt.port')}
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
          {t('mqtt.username')}
          <input
            autoComplete="off"
            maxLength={200}
            value={form.username}
            onChange={(event) => change({ username: event.target.value })}
          />
        </label>
        <label>
          {t('mqtt.password')}
          <input
            type="password"
            autoComplete="new-password"
            maxLength={500}
            value={form.password ?? ''}
            onChange={(event) => change({ password: event.target.value })}
          />
          {hasPassword && <span className="hint">{t('mqtt.passwordStored')}</span>}
        </label>
        <label className="switch">
          <input
            type="checkbox"
            checked={form.tls}
            onChange={(event) =>
              change({ tls: event.target.checked, port: event.target.checked ? 8883 : 1883 })
            }
          />
          {t('mqtt.tls')}
        </label>
        <ErrorText error={error} />
        {tested && !error && <p role="status">✓ {t('knx.testOk')}</p>}
        <div className="actions">
          <button
            type="button"
            disabled={busy || !form.host}
            onClick={() => {
              setTested(false);
              void run(async () => {
                await api.testMqtt(form);
                setTested(true);
              });
            }}
          >
            {t(busy ? 'knx.working' : 'knx.test')}
          </button>
          <button type="submit" disabled={busy}>
            {t('knx.save')}
          </button>
          {driver && (
            <button
              type="button"
              className="quiet"
              disabled={busy}
              onClick={() => void run(async () => void (await api.disconnectMqtt()))}
            >
              {t('knx.disconnect')}
            </button>
          )}
        </div>
      </form>
    </section>
  );
}

interface Row extends MqttFound {
  chosen: boolean;
  space_id: number | null;
}

/** The room that a device names itself. */
const roomOf = (area: string | null, { spaces }: DeviceSetup) =>
  spaces.find((space) => space.name.toLowerCase() === area?.toLowerCase())?.id ?? null;

function SearchCard({
  onTopics,
  onTaken,
}: {
  onTopics: (topics: MqttTopic[]) => void;
  onTaken: () => void;
}) {
  const { t } = useTranslation();
  const [setup, setSetup] = useState<DeviceSetup | null>(null);
  const [result, setResult] = useState<MqttSearch | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [made, setMade] = useState(0);
  const { busy, error, run } = useTask();
  const chosen = rows.filter((row) => row.chosen && row.name.trim());
  const change = (key: string, changes: Partial<Row>) =>
    setRows((all) => all.map((row) => (row.key === key ? { ...row, ...changes } : row)));

  async function search() {
    const [found, rooms] = await Promise.all([api.searchMqtt(), api.deviceSetup()]);
    setSetup(rooms);
    setResult(found);
    setRows(
      found.devices
        .filter((device) => !device.known)
        .map((device) => ({ ...device, chosen: false, space_id: roomOf(device.area, rooms) })),
    );
    onTopics(found.topics);
  }

  async function take() {
    await api.takeMqtt(chosen.map(({ key, name, space_id }) => ({ key, name, space_id })));
    setMade(chosen.length);
    setRows((all) => all.filter((row) => !chosen.includes(row)));
    onTaken();
  }

  return (
    <section className="card wide" aria-labelledby="mqtt-search-title">
      <h2 id="mqtt-search-title">{t('mqttSearch.title')}</h2>
      <p>{t('mqttSearch.intro')}</p>
      <div className="actions">
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setMade(0);
            void run(search);
          }}
        >
          {t(busy ? 'knx.working' : 'mqttSearch.start')}
        </button>
      </div>
      <ErrorText error={error} />
      {made > 0 && <p role="status">✓ {t('mqttSearch.made', { count: made })}</p>}
      {result && setup && rows.length === 0 && made === 0 && (
        <p className="hint">
          {t(result.devices.length > 0 ? 'mqttSearch.allKnown' : 'mqttSearch.none')}
        </p>
      )}
      {setup && rows.length > 0 && (
        <>
          <label className="switch">
            <input
              type="checkbox"
              checked={rows.every((row) => row.chosen)}
              onChange={(event) =>
                setRows(rows.map((row) => ({ ...row, chosen: event.target.checked })))
              }
            />
            {t('suggestions.all')}
          </label>
          <ul className="datapoints suggestions">
            {rows.map((row) => (
              <li key={row.key}>
                <input
                  type="checkbox"
                  aria-label={t('suggestions.take', { name: row.name })}
                  checked={row.chosen}
                  onChange={(event) => change(row.key, { chosen: event.target.checked })}
                />
                <div>
                  <input
                    aria-label={t('devices.name')}
                    maxLength={200}
                    value={row.name}
                    onChange={(event) => change(row.key, { name: event.target.value })}
                  />
                  <span className="hint">
                    {t(`kind.${row.kind}`)}: {row.slots.map((slot) => t(`slot.${slot}`)).join(', ')}
                  </span>
                </div>
                <select
                  aria-label={t('devices.room')}
                  value={row.space_id ?? ''}
                  onChange={(event) =>
                    change(row.key, { space_id: Number(event.target.value) || null })
                  }
                >
                  <SpaceOptions spaces={setup.spaces} none={t('home.noRoom')} />
                </select>
              </li>
            ))}
          </ul>
          <div className="actions">
            <button
              type="button"
              disabled={busy || chosen.length === 0}
              onClick={() => void run(take)}
            >
              {t('suggestions.apply', { count: chosen.length })}
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function PointsCard({ topics, version }: { topics: MqttTopic[]; version: number }) {
  const { t } = useTranslation();
  const { datapoints } = useLive();
  const [stored, setStored] = useState<MqttDatapoint[]>([]);
  const [editing, setEditing] = useState<MqttDatapoint | 'new' | null>(null);
  const [filter, setFilter] = useState('');
  const { busy, error, run } = useTask();
  const load = useCallback(async () => setStored(await api.mqttDatapoints()), []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: devices were taken over
  useEffect(() => {
    void run(load);
  }, [run, load, version]);

  const live = new Map(datapoints.map((point) => [point.id, point]));
  const matches = stored.filter((point) =>
    `${point.name} ${point.topic} ${point.path}`.toLowerCase().includes(filter.toLowerCase()),
  );
  const close = async () => {
    setEditing(null);
    await load();
  };
  return (
    <section className="card wide" aria-labelledby="mqtt-points-title">
      <h2 id="mqtt-points-title">{t('datapoints.title')}</h2>
      <p>{t('mqttPoints.intro')}</p>
      {editing === null ? (
        <div className="actions">
          <button type="button" onClick={() => setEditing('new')}>
            {t('datapoints.add')}
          </button>
        </div>
      ) : (
        <PointForm
          key={editing === 'new' ? 'new' : editing.id}
          point={editing === 'new' ? null : editing}
          topics={topics}
          busy={busy}
          onCancel={() => setEditing(null)}
          onSave={(input) =>
            void run(async () => {
              if (editing === 'new') await api.addMqttDatapoint(input);
              else await api.changeMqttDatapoint(editing.id, input);
              await close();
            })
          }
          onDelete={() =>
            void run(async () => {
              if (editing !== 'new') await api.deleteMqttDatapoint(editing.id);
              await close();
            })
          }
        />
      )}
      <ErrorText error={error} />
      {stored.length === 0 ? (
        <p className="hint">{t('datapoints.empty')}</p>
      ) : (
        <input
          type="search"
          aria-label={t('mqttPoints.filter')}
          placeholder={t('mqttPoints.filter')}
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
      )}
      <ul className="datapoints">
        {matches.slice(0, SHOWN).map((point) => {
          const current = live.get(point.id);
          return (
            <li key={point.id}>
              <div className="grow">
                <span id={`point-${point.id}`}>{point.name}</span>
                <button type="button" className="quiet address" onClick={() => setEditing(point)}>
                  {[point.topic, point.path].filter(Boolean).join(' · ')}
                </button>
              </div>
              {current?.writable && <Command point={current} />}
              {current?.readable && <Status point={current} />}
            </li>
          );
        })}
      </ul>
      {matches.length > SHOWN && (
        <p className="hint">{t('common.more', { count: matches.length - SHOWN })}</p>
      )}
    </section>
  );
}

interface FormProps {
  point: MqttDatapoint | null;
  topics: MqttTopic[];
  busy: boolean;
  onSave: (input: MqttDatapointInput) => void;
  onDelete: () => void;
  onCancel: () => void;
}

function PointForm({ point, topics, busy, onSave, onDelete, onCancel }: FormProps) {
  const { t } = useTranslation();
  const [form, setForm] = useState<MqttDatapointInput>(() => {
    if (!point) return EMPTY;
    const { id: _, ...input } = point;
    return input;
  });
  const change = (changes: Partial<MqttDatapointInput>) => setForm({ ...form, ...changes });
  const text = (
    key: 'name' | 'topic' | 'path' | 'unit' | 'on' | 'off',
    label: string,
    more: InputHTMLAttributes<HTMLInputElement> = {},
    hint = '',
  ) => (
    <label>
      {label}
      <input
        value={form[key]}
        autoComplete="off"
        onChange={(event) => change({ [key]: event.target.value })}
        {...more}
      />
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
  const number = (key: 'low' | 'high') => (
    <label>
      {t(`mqttPoints.${key}`)}
      <input
        type="number"
        step="any"
        required
        value={form[key]}
        onChange={(event) => change({ [key]: Number(event.target.value) })}
      />
    </label>
  );
  const type = form.value_type;
  const sample = topics.find((topic) => topic.topic === form.topic)?.sample;
  return (
    <form
      className="fields"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(form);
      }}
    >
      {text('name', t('datapoints.name'), { required: true, maxLength: 200 })}
      <label>
        {t('datapoints.kind')}
        <select
          value={form.writable ? 'command' : 'status'}
          onChange={(event) => {
            const writable = event.target.value === 'command';
            change({
              writable,
              ...(!writable && type === 'trigger' ? { value_type: 'switch' } : {}),
            });
          }}
        >
          {['status', 'command'].map((kind) => (
            <option key={kind} value={kind}>
              {t(`datapoints.kinds.${kind}`)}
            </option>
          ))}
        </select>
      </label>
      {text(
        'topic',
        t('mqttPoints.topic'),
        { required: true, maxLength: 150, list: 'mqtt-topics', placeholder: 'zigbee2mqtt/Lampe' },
        topics.length === 0 ? t('mqttPoints.topicHint') : '',
      )}
      <datalist id="mqtt-topics">
        {topics.map(({ topic }) => (
          <option key={topic} value={topic} />
        ))}
      </datalist>
      {sample !== undefined && (
        <p className="hint sample">{t('mqttPoints.sample', { text: sample })}</p>
      )}
      {text(
        'path',
        t('mqttPoints.path'),
        { maxLength: 40, placeholder: 'state' },
        t('mqttPoints.pathHint'),
      )}
      <label>
        {t('mqttPoints.type')}
        <select
          value={type}
          onChange={(event) =>
            change({ value_type: event.target.value as MqttDatapointInput['value_type'] })
          }
        >
          {MQTT_TYPES.filter((name) => form.writable || name !== 'trigger').map((name) => (
            <option key={name} value={name}>
              {t(`mqttPoints.types.${name}`)}
            </option>
          ))}
        </select>
      </label>
      {['switch', 'up_down', 'open_closed'].includes(type) && (
        <div className="pair">
          {text('on', t('mqttPoints.word', { value: t(`command.${type}.true`) }), {
            required: true,
            maxLength: 100,
          })}
          {text('off', t('mqttPoints.word', { value: t(`command.${type}.false`) }), {
            required: true,
            maxLength: 100,
          })}
        </div>
      )}
      {type === 'trigger' &&
        text('on', t('mqttPoints.message'), { required: true, maxLength: 100 })}
      {type === 'percent' && (
        <div className="pair">
          {number('low')}
          {number('high')}
        </div>
      )}
      {type === 'number' &&
        text('unit', t('mqttPoints.unit'), { maxLength: 16, placeholder: '°C' })}
      {type === 'kelvin' && (
        <label className="switch">
          <input
            type="checkbox"
            checked={form.mired}
            onChange={(event) => change({ mired: event.target.checked })}
          />
          {t('mqttPoints.mired')}
        </label>
      )}
      <div className="actions">
        <button type="submit" disabled={busy}>
          {t('datapoints.save')}
        </button>
        <button type="button" className="quiet" onClick={onCancel}>
          {t('datapoints.cancel')}
        </button>
        {point && (
          <button type="button" className="quiet danger" disabled={busy} onClick={onDelete}>
            {t('datapoints.delete')}
          </button>
        )}
      </div>
    </form>
  );
}
