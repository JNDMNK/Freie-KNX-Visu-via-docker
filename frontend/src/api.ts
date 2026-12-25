export interface SessionState {
  setup_required: boolean;
  user: { username: string; role: 'admin' | 'user' } | null;
  version: string | null;
  /** Of the house, for every time shown. */
  timezone: string | null;
}

export interface UpdateStatus {
  enabled: boolean;
  current_version: string;
  latest_version: string | null;
  update_available: boolean;
  notes: string | null;
  release_url: string | null;
  checked_at: string | null;
  error: string | null;
  scan_active: boolean | null;
}

export interface PanelTest {
  run_id: string;
  client_ip: string;
  user_agent: string;
  results: Record<string, string>;
  started_at: string;
  last_seen_at: string;
}

export type SimulatorAction = 'interrupt' | 'restore' | 'wall_switch';

export const KNX_MODES = [
  'tunnel_udp',
  'tunnel_tcp',
  'tunnel_secure',
  'routing',
  'routing_secure',
] as const;
export type KnxMode = (typeof KNX_MODES)[number];

export interface KnxInput {
  mode: KnxMode;
  host: string | null;
  port: number;
  route_back: boolean;
  individual_address: string | null;
  multicast_group: string;
  /** Sent once, never returned. Left out, the server keeps what it has. */
  keyring?: string;
  keyring_password?: string;
}

export interface KnxStatus {
  enabled: boolean;
  settings: KnxInput | null;
  has_keyring: boolean;
}

export interface Gateway {
  name: string;
  host: string;
  port: number;
  tunnel_udp: boolean;
  tunnel_tcp: boolean;
  tunnel_secure: boolean;
  routing: boolean;
}

export interface KnxTelegram {
  number: number;
  at: string;
  outgoing: boolean;
  source: string;
  address: string;
  name: string | null;
  kind: 'read' | 'write' | 'response';
  value: boolean | number | string | null;
  unit: string | null;
  raw: string;
}

export interface KnxDatapointInput {
  name: string;
  address: string;
  dpt: string;
  readable: boolean;
  writable: boolean;
}

export interface KnxDatapoint extends KnxDatapointInput {
  id: number;
}

export interface ImportAddress {
  address: string;
  name: string;
  dpt: string | null;
}

export interface ImportPreview {
  token: string;
  project_name: string;
  addresses: number;
  new: ImportAddress[];
  changed: { subject: string; field: 'name' | 'dpt'; old: string; new: string }[];
  /** In the app, but no longer in the project. */
  missing: ImportAddress[];
  /** Devices that use a missing address. */
  affected: string[];
  /** Without a data type the app can use. */
  open: ImportAddress[];
  spaces: string[];
  new_spaces: string[];
  missing_spaces: string[];
  functions: number;
}

export interface ImportStatus {
  file_name: string | null;
  imported_at: string | null;
  missing: ImportAddress[];
  /** Devices that use a missing address. */
  affected: string[];
  open: ImportAddress[];
}

export interface Space {
  id: number;
  parent_id: number | null;
  kind: string;
  name: string;
  hidden: boolean;
}

export type SpaceInput = Omit<Space, 'id'>;

export interface Device {
  id: number;
  kind: string;
  category: string;
  name: string;
  space_id: number | null;
  favorite: boolean;
  hidden: boolean;
  /** Ask before every command. */
  confirm: boolean;
  inverted: boolean;
  /** Of the scene. */
  number: number | null;
  /** Datapoint ids by purpose, for example `switch` and `switch_status`. */
  slots: Record<string, number>;
}

export type DeviceInput = Omit<Device, 'id' | 'category'> & { source_id?: string | null };

/** Shows one device, or leads to another plan or room. Places are fractions of the plan. */
export interface PlanSymbol {
  id: string;
  device_id: number | null;
  plan_id: number | null;
  space_id: number | null;
  x: number;
  y: number;
  /** Fraction of the width of the plan. */
  size: number;
  rotation: number;
  icon: string | null;
  label: 'none' | 'name' | 'status' | 'both';
  /** Replaces the name. */
  text: string;
  color_on: string | null;
  color_off: string | null;
}

export interface Plan {
  id: number;
  name: string;
  space_id: number | null;
  width: number;
  height: number;
  /** The address of the picture. */
  image: string;
  symbols: PlanSymbol[];
}

/** `symbols` is the draft here. */
export interface AdminPlan extends Plan {
  published: boolean;
  /** The draft differs from what users see. */
  changed: boolean;
}

export const SCREENS = ['pc', 'tablet', 'phone'] as const;
/** The class of a device, which decides about the layout. */
export type Screen = (typeof SCREENS)[number];

/** A wall panel has its own simple pages, so the app itself never runs as this class. */
export const CLASSES = [...SCREENS, 'panel'] as const;
export type ScreenClass = (typeof CLASSES)[number];

export const PARTS = ['overview', 'favorites', 'scenes', 'rooms'] as const;

export interface ScreenSettings {
  /** The page to begin with, as in the address: `raum/5`. Null: as set for the whole view. */
  start: string | null;
  tiles: 'small' | 'medium' | 'large';
  /** Parts of the start page that are left out. */
  hidden: (typeof PARTS)[number][];
}

export interface ViewSettings extends Record<ScreenClass, ScreenSettings> {
  mode: 'both' | 'rooms' | 'map';
  start: 'raeume' | 'karte';
}

export interface ViewInput {
  name: string;
  settings: ViewSettings;
  /** With everything in them. */
  spaces: number[];
  plans: number[];
  /** Exceptions from the rooms. */
  devices_shown: number[];
  devices_left_out: number[];
}

export interface View extends ViewInput {
  id: number;
}

export interface UserInput {
  username: string;
  role: 'admin' | 'user';
  grants: { view_id: number; operate: boolean }[];
  /** Left out, the old one stays. */
  password?: string;
}

export interface User extends UserInput {
  id: number;
  two_factor: boolean;
}

export interface TwoFactor {
  enabled: boolean;
  /** How many are left. */
  recovery_codes: number;
}

/** The way through a reverse proxy. */
export interface RemoteAccess {
  domain: string | null;
  proxies: string[];
  admins_need_code: boolean;
}

export interface AccessState {
  settings: RemoteAccess;
  /** Trusted by the settings of the container. */
  fixed_proxies: string[];
  /** Forwarded something lately, but are not trusted. */
  seen: { ip: string; host: string; at: string }[];
  /** How this browser reached the app. */
  connection: { ip: string; https: boolean; via_proxy: boolean; trusted: boolean };
}

export interface AccessCheck {
  name: 'domain' | 'certificate' | 'app' | 'client' | 'websocket' | 'panel';
  ok: boolean;
  result: string;
  detail: string | null;
}

export interface PanelInput {
  name: string;
  view_id: number;
  operate: boolean;
}

export interface Panel extends PanelInput {
  id: number;
  last_seen_at: string | null;
}

/** One view. Null as `view` means everything, for admins only. */
export interface Home {
  view: number | null;
  views: { id: number; name: string }[];
  settings: ViewSettings;
  spaces: Space[];
  devices: Device[];
  plans: Plan[];
}

export interface DeviceSetup extends Pick<Home, 'spaces' | 'devices'> {
  kinds: Record<
    string,
    { category: string; slots: Record<string, { types: string[]; command: boolean }> }
  >;
  datapoints: {
    id: number;
    name: string;
    address: string;
    value_type: string;
    readable: boolean;
    writable: boolean;
    /** Where the ETS project uses the address. */
    rooms: string[];
  }[];
}

export interface MqttInput {
  host: string;
  port: number;
  tls: boolean;
  username: string;
  /** Left out: keep the stored one. */
  password?: string;
}

export interface MqttStatus {
  enabled: boolean;
  settings: MqttInput | null;
  has_password: boolean;
}

export interface MqttTopic {
  topic: string;
  /** The beginning of its latest message. */
  sample: string;
}

/** A device that another system offers. */
export interface FoundDevice {
  key: string;
  kind: string;
  name: string;
  area: string | null;
  slots: string[];
  /** Is a device already. */
  known: boolean;
}

export interface ChosenDevice {
  key: string;
  name: string;
  space_id: number | null;
}

export interface HomeAssistantInput {
  url: string;
  /** Left out: keep the stored one. */
  token?: string;
}

export interface HomeAssistantStatus {
  enabled: boolean;
  url: string | null;
  has_token: boolean;
}

export interface MqttSearch {
  devices: FoundDevice[];
  topics: MqttTopic[];
}

export const MQTT_TYPES = [
  'switch',
  'open_closed',
  'up_down',
  'trigger',
  'percent',
  'number',
  'kelvin',
  'text',
] as const;

export interface MqttDatapointInput {
  name: string;
  topic: string;
  /** The field in a JSON message. */
  path: string;
  value_type: (typeof MQTT_TYPES)[number];
  unit: string;
  writable: boolean;
  on: string;
  off: string;
  low: number;
  high: number;
  mired: boolean;
}

export interface MqttDatapoint extends MqttDatapointInput {
  id: number;
}

export const MODBUS_KINDS = ['sunspec', 'janitza', 'other'] as const;

export interface ModbusConnectionInput {
  name: string;
  /** sunspec: inverters, for example from Fronius. */
  kind: (typeof MODBUS_KINDS)[number];
  host: string;
  port: number;
  unit: number;
}

export interface ModbusConnection extends ModbusConnectionInput {
  id: string;
  /** null: not asked yet. */
  connected: boolean | null;
  problem: string | null;
}

export const REGISTER_TYPES = [
  'int16',
  'uint16',
  'int32',
  'uint32',
  'int64',
  'uint64',
  'float32',
  'float64',
] as const;

export type RegisterType = (typeof REGISTER_TYPES)[number];

export interface ModbusRegisterInput {
  name: string;
  /** The id of its connection. */
  device: string;
  unit: number;
  function: 3 | 4;
  register_number: number;
  type: RegisterType;
  /** The low word comes first. */
  swapped: boolean;
  factor: number;
  measure: string;
}

export interface ModbusRegister extends ModbusRegisterInput {
  id: number;
}

export type Suggestion = Pick<Device, 'kind' | 'name' | 'space_id' | 'slots'> & {
  source_id: string | null;
};

export interface Activity {
  id: number;
  at: string;
  who: string;
  source: 'user' | 'panel' | 'schedule';
  device: string;
  room: string | null;
  /** What was operated. Null for a datapoint without a device. */
  slot: string | null;
  value_type: string;
  unit: string | null;
  value: boolean | number | string | null;
  /** Why it was refused. */
  error: string | null;
}

export interface ScheduleAction {
  device_id: number;
  slot: string;
  value: boolean | number | string;
}

/** Minutes count from midnight at the house. */
export interface ScheduleInput {
  name: string;
  enabled: boolean;
  /** 0 is Monday. */
  days: number[];
  start: 'time' | 'sunrise' | 'sunset';
  minute: number;
  /** Minutes after the sun event, or before it if negative. */
  offset: number;
  earliest: number | null;
  latest: number | null;
  actions: ScheduleAction[];
}

export interface Schedule extends ScheduleInput {
  id: number;
  next_run: string | null;
  last_run_at: string | null;
  last_error: string | null;
}

export type Span = 'day' | 'week' | 'year';

export interface CurveMoment {
  at: string;
  /** The average, or what a meter counted. Null: nothing is known. */
  value: number | null;
  low: number | null;
  high: number | null;
}

/** What a device measured over time. */
export interface Curve {
  /** Lies in what is shown, like 2026-12-25. */
  day: string;
  /** Of a meter: how much was used, not what it reads. */
  counted: boolean;
  unit: string | null;
  start: string;
  end: string;
  /** Minutes from one moment to the next. */
  step: number;
  moments: CurveMoment[];
  /** The first record there is. */
  since: string | null;
}

export interface PlaceInput {
  timezone: string;
  latitude: number | null;
  longitude: number | null;
}

export interface Place extends PlaceInput {
  /** Of today. Null without a position, or when the sun does not rise. */
  sunrise: string | null;
  sunset: string | null;
}

export interface ScheduleSetup {
  place: Place;
  schedules: Schedule[];
}

export interface StoredBackup {
  name: string;
  reason: 'migration' | 'restore';
  created_at: string;
  size: number;
}

/** Which steps of the setup are done. */
export interface Guide {
  active: boolean;
  connection: boolean;
  datapoints: boolean;
  devices: boolean;
  plans: boolean;
  users: boolean;
  access: boolean;
}

export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly retryAfter = 0,
  ) {
    super(code);
  }
}

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE';

async function request<T>(
  method: Method,
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  let response: Response;
  const isFile = body instanceof Blob;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: {
        'X-KNX-Visu': '1', // proves the request comes from this app, see middleware.py
        ...(body === undefined || isFile ? {} : { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: body === undefined || isFile ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('network');
  }
  if (response.status === 204) return undefined as T;
  if (response.headers.get('Content-Type') === 'application/octet-stream') {
    return (await response.blob()) as T;
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const code = typeof data?.detail === 'string' ? data.detail : 'unknown';
    throw new ApiError(code, Number(response.headers.get('Retry-After') ?? 0));
  }
  return data as T;
}

export const api = {
  session: () => request<SessionState>('GET', '/session'),
  setup: (username: string, password: string) =>
    request<SessionState>('POST', '/setup', { username, password }),
  login: (username: string, password: string, code?: string) =>
    request<SessionState>('POST', '/login', { username, password, code }),
  twoFactor: () => request<TwoFactor>('GET', '/two-factor'),
  startTwoFactor: () => request<{ secret: string; picture: string }>('POST', '/two-factor/start'),
  enableTwoFactor: (password: string, secret: string, code: string) =>
    request<{ codes: string[] }>('POST', '/two-factor', { password, secret, code }),
  renewRecoveryCodes: (password: string) =>
    request<{ codes: string[] }>('POST', '/two-factor/recovery-codes', { password }),
  disableTwoFactor: (password: string) => request<void>('POST', '/two-factor/off', { password }),
  access: () => request<AccessState>('GET', '/admin/access'),
  saveAccess: (settings: RemoteAccess) => request<RemoteAccess>('PUT', '/admin/access', settings),
  testAccess: () => request<AccessCheck[]>('POST', '/admin/access/test'),
  logout: () => request<void>('POST', '/logout'),
  updates: () => request<UpdateStatus>('GET', '/admin/updates'),
  checkUpdates: () => request<UpdateStatus>('POST', '/admin/updates/check'),
  setUpdateCheck: (enabled: boolean) => request<UpdateStatus>('PUT', '/admin/updates', { enabled }),
  simulator: () => request<{ enabled: boolean }>('GET', '/admin/simulator'),
  setSimulator: (enabled: boolean) =>
    request<{ enabled: boolean }>('PUT', '/admin/simulator', { enabled }),
  simulatorAction: (action: SimulatorAction) =>
    request<void>('POST', '/admin/simulator/action', { action }),
  changePassword: (current: string, password: string) =>
    request<void>('PUT', '/password', { current, new: password }),
  home: (view: number | null) =>
    request<Home>('GET', view === null ? '/home' : `/home?view=${view}`),
  users: () => request<User[]>('GET', '/admin/users'),
  addUser: (input: UserInput) => request<User>('POST', '/admin/users', input),
  changeUser: (id: number, input: UserInput) => request<User>('PUT', `/admin/users/${id}`, input),
  resetTwoFactor: (id: number) => request<void>('DELETE', `/admin/users/${id}/two-factor`),
  deleteUser: (id: number) => request<void>('DELETE', `/admin/users/${id}`),
  views: () => request<View[]>('GET', '/admin/views'),
  addView: (input: ViewInput) => request<View>('POST', '/admin/views', input),
  changeView: (id: number, input: ViewInput) => request<View>('PUT', `/admin/views/${id}`, input),
  orderViews: (ids: number[]) => request<void>('PUT', '/admin/views/order', { ids }),
  deleteView: (id: number) => request<void>('DELETE', `/admin/views/${id}`),
  deviceSetup: () => request<DeviceSetup>('GET', '/admin/rooms'),
  addSpace: (input: SpaceInput) => request<Space>('POST', '/admin/spaces', input),
  changeSpace: (id: number, input: SpaceInput) =>
    request<Space>('PUT', `/admin/spaces/${id}`, input),
  deleteSpace: (id: number) => request<void>('DELETE', `/admin/spaces/${id}`),
  orderSpaces: (ids: number[]) => request<void>('PUT', '/admin/spaces/order', { ids }),
  plans: () => request<AdminPlan[]>('GET', '/admin/plans'),
  addPlan: (name: string, picture: Blob) =>
    request<AdminPlan>('POST', `/admin/plans/image?name=${encodeURIComponent(name)}`, picture),
  changePlanPicture: (id: number, picture: Blob) =>
    request<AdminPlan>('PUT', `/admin/plans/${id}/image`, picture),
  changePlan: (id: number, input: Pick<Plan, 'name' | 'space_id'>) =>
    request<AdminPlan>('PUT', `/admin/plans/${id}`, input),
  orderPlans: (ids: number[]) => request<void>('PUT', '/admin/plans/order', { ids }),
  savePlanDraft: (id: number, symbols: PlanSymbol[]) =>
    request<AdminPlan>('PUT', `/admin/plans/${id}/draft`, { symbols }),
  publishPlan: (id: number) => request<AdminPlan>('POST', `/admin/plans/${id}/publish`),
  discardPlanDraft: (id: number) => request<AdminPlan>('POST', `/admin/plans/${id}/discard`),
  deletePlan: (id: number) => request<void>('DELETE', `/admin/plans/${id}`),
  matchingSlots: (datapoint: number, kind: string) =>
    request<Record<string, number>>(
      'GET',
      `/admin/suggestions/slots?datapoint_id=${datapoint}&kind=${kind}`,
    ),
  suggestions: () => request<Suggestion[]>('GET', '/admin/suggestions'),
  addDevices: (inputs: DeviceInput[]) => request<Device[]>('POST', '/admin/devices', inputs),
  changeDevice: (id: number, input: DeviceInput) =>
    request<Device>('PUT', `/admin/devices/${id}`, input),
  deleteDevice: (id: number) => request<void>('DELETE', `/admin/devices/${id}`),
  orderDevices: (ids: number[]) => request<void>('PUT', '/admin/devices/order', { ids }),
  mqtt: () => request<MqttStatus>('GET', '/admin/mqtt'),
  saveMqtt: (input: MqttInput) => request<MqttStatus>('PUT', '/admin/mqtt', input),
  disconnectMqtt: () => request<MqttStatus>('DELETE', '/admin/mqtt'),
  testMqtt: (input: MqttInput) => request<void>('POST', '/admin/mqtt/test', input),
  searchMqtt: () => request<MqttSearch>('POST', '/admin/mqtt/search'),
  takeMqtt: (chosen: ChosenDevice[]) => request<Device[]>('POST', '/admin/mqtt/devices', chosen),
  homeAssistant: () => request<HomeAssistantStatus>('GET', '/admin/home-assistant'),
  saveHomeAssistant: (input: HomeAssistantInput) =>
    request<HomeAssistantStatus>('PUT', '/admin/home-assistant', input),
  disconnectHomeAssistant: () => request<HomeAssistantStatus>('DELETE', '/admin/home-assistant'),
  testHomeAssistant: (input: HomeAssistantInput) =>
    request<void>('POST', '/admin/home-assistant/test', input),
  searchHomeAssistant: () => request<FoundDevice[]>('POST', '/admin/home-assistant/search'),
  takeHomeAssistant: (chosen: ChosenDevice[]) =>
    request<Device[]>('POST', '/admin/home-assistant/devices', chosen),
  modbus: () => request<ModbusConnection[]>('GET', '/admin/modbus'),
  addModbus: (input: ModbusConnectionInput) =>
    request<void>('POST', '/admin/modbus/connections', input),
  changeModbus: (id: string, input: ModbusConnectionInput) =>
    request<void>('PUT', `/admin/modbus/connections/${id}`, input),
  deleteModbus: (id: string) => request<void>('DELETE', `/admin/modbus/connections/${id}`),
  /** How many values the device offers. */
  testModbus: (input: ModbusConnectionInput) =>
    request<number>('POST', '/admin/modbus/test', input),
  searchModbus: () => request<FoundDevice[]>('POST', '/admin/modbus/search'),
  takeModbus: (chosen: ChosenDevice[]) =>
    request<Device[]>('POST', '/admin/modbus/devices', chosen),
  modbusRegisters: () => request<ModbusRegister[]>('GET', '/admin/modbus/registers'),
  addModbusRegister: (input: ModbusRegisterInput) =>
    request<ModbusRegister>('POST', '/admin/modbus/registers', input),
  changeModbusRegister: (id: number, input: ModbusRegisterInput) =>
    request<ModbusRegister>('PUT', `/admin/modbus/registers/${id}`, input),
  deleteModbusRegister: (id: number) => request<void>('DELETE', `/admin/modbus/registers/${id}`),
  mqttDatapoints: () => request<MqttDatapoint[]>('GET', '/admin/mqtt/datapoints'),
  addMqttDatapoint: (input: MqttDatapointInput) =>
    request<MqttDatapoint>('POST', '/admin/mqtt/datapoints', input),
  changeMqttDatapoint: (id: number, input: MqttDatapointInput) =>
    request<MqttDatapoint>('PUT', `/admin/mqtt/datapoints/${id}`, input),
  deleteMqttDatapoint: (id: number) => request<void>('DELETE', `/admin/mqtt/datapoints/${id}`),
  knx: () => request<KnxStatus>('GET', '/admin/knx'),
  saveKnx: (input: KnxInput) => request<KnxStatus>('PUT', '/admin/knx', input),
  disconnectKnx: () => request<KnxStatus>('DELETE', '/admin/knx'),
  testKnx: (input: KnxInput) => request<void>('POST', '/admin/knx/test', input),
  searchKnx: () => request<Gateway[]>('POST', '/admin/knx/search'),
  knxTelegrams: (after: number) =>
    request<KnxTelegram[]>('GET', `/admin/knx/telegrams?after=${after}`),
  knxDatapoints: () => request<KnxDatapoint[]>('GET', '/admin/knx/datapoints'),
  addKnxDatapoint: (input: KnxDatapointInput) =>
    request<KnxDatapoint>('POST', '/admin/knx/datapoints', input),
  changeKnxDatapoint: (id: number, input: KnxDatapointInput) =>
    request<KnxDatapoint>('PUT', `/admin/knx/datapoints/${id}`, input),
  deleteKnxDatapoint: (id: number) => request<void>('DELETE', `/admin/knx/datapoints/${id}`),
  importStatus: () => request<ImportStatus>('GET', '/admin/knx/import'),
  uploadProject: (file: File, password: string) =>
    request<ImportPreview>(
      'POST',
      `/admin/knx/import?file_name=${encodeURIComponent(file.name)}`,
      file,
      password ? { 'X-Project-Password': encodeURIComponent(password) } : {},
    ),
  applyImport: (token: string) =>
    request<ImportStatus>('POST', '/admin/knx/import/apply', { token }),
  discardImport: () => request<void>('DELETE', '/admin/knx/import'),
  guide: () => request<Guide>('GET', '/admin/guide'),
  endGuide: () => request<void>('DELETE', '/admin/guide'),
  activity: (search: string, before: number | null) =>
    request<{ entries: Activity[]; more: boolean }>(
      'GET',
      `/admin/activity?search=${encodeURIComponent(search)}${before === null ? '' : `&before=${before}`}`,
    ),
  schedules: () => request<ScheduleSetup>('GET', '/admin/schedules'),
  addSchedule: (input: ScheduleInput) => request<Schedule>('POST', '/admin/schedules', input),
  changeSchedule: (id: number, input: ScheduleInput) =>
    request<Schedule>('PUT', `/admin/schedules/${id}`, input),
  enableSchedule: (id: number, enabled: boolean) =>
    request<void>('PUT', `/admin/schedules/${id}/enabled`, { enabled }),
  deleteSchedule: (id: number) => request<void>('DELETE', `/admin/schedules/${id}`),
  runSchedule: (id: number) =>
    request<{ error: string | null }>('POST', `/admin/schedules/${id}/run`),
  changePlace: (input: PlaceInput) => request<Place>('PUT', '/admin/place', input),
  history: (device: number, span: Span, day: string | null) =>
    request<Curve>('GET', `/devices/${device}/history?span=${span}${day ? `&day=${day}` : ''}`),
  backups: () => request<StoredBackup[]>('GET', '/admin/backups'),
  createBackup: (password: string, file_password: string) =>
    request<Blob>('POST', '/admin/backups', { password, file_password }),
  restoreStored: (name: string, password: string) =>
    request<void>('POST', '/admin/backups/restore', { name, password }),
  restoreFile: (file: File, password: string, filePassword: string) =>
    request<void>('POST', '/admin/backups/upload', file, {
      'X-Password': encodeURIComponent(password),
      'X-File-Password': encodeURIComponent(filePassword),
    }),
  /** Only before there is an account. */
  restoreFirst: (file: File, filePassword: string) =>
    request<void>('POST', '/setup/restore', file, {
      'X-File-Password': encodeURIComponent(filePassword),
    }),
  panels: () => request<Panel[]>('GET', '/admin/panels'),
  /** The key is in this answer only. */
  addPanel: (input: PanelInput) => request<Panel & { key: string }>('POST', '/admin/panels', input),
  changePanel: (id: number, input: PanelInput) =>
    request<Panel>('PUT', `/admin/panels/${id}`, input),
  renewPanelKey: (id: number) =>
    request<Panel & { key: string }>('POST', `/admin/panels/${id}/key`),
  deletePanel: (id: number) => request<void>('DELETE', `/admin/panels/${id}`),
  panelTests: () => request<PanelTest[]>('GET', '/admin/panel-tests'),
};
