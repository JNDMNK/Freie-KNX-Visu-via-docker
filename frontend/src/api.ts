export interface SessionState {
  setup_required: boolean;
  user: { username: string; role: 'admin' | 'user' } | null;
  version: string | null;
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
  open: ImportAddress[];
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
  const isFile = body instanceof File;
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
  login: (username: string, password: string) =>
    request<SessionState>('POST', '/login', { username, password }),
  logout: () => request<void>('POST', '/logout'),
  updates: () => request<UpdateStatus>('GET', '/admin/updates'),
  checkUpdates: () => request<UpdateStatus>('POST', '/admin/updates/check'),
  setUpdateCheck: (enabled: boolean) => request<UpdateStatus>('PUT', '/admin/updates', { enabled }),
  simulator: () => request<{ enabled: boolean }>('GET', '/admin/simulator'),
  setSimulator: (enabled: boolean) =>
    request<{ enabled: boolean }>('PUT', '/admin/simulator', { enabled }),
  simulatorAction: (action: SimulatorAction) =>
    request<void>('POST', '/admin/simulator/action', { action }),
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
  panelTests: () => request<PanelTest[]>('GET', '/admin/panel-tests'),
};
