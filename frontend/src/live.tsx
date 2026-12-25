import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import { ApiError } from './api';

export type Value = boolean | number | string;
export type ValueType =
  | 'switch'
  | 'up_down'
  | 'trigger'
  | 'open_closed'
  | 'percent'
  | 'number'
  | 'text'
  | 'color'
  | 'color_white'
  | 'kelvin'
  | 'scene'
  | 'mode';

export const MODES = ['auto', 'comfort', 'standby', 'economy', 'building_protection'] as const;

interface Reading {
  value: Value | null;
  state: 'unknown' | 'current' | 'stale';
  reported_at: string | null;
}

export interface Datapoint extends Reading {
  id: number;
  driver_id: number;
  name: string;
  value_type: ValueType;
  unit: string | null;
  readable: boolean;
  writable: boolean;
}

export interface DriverInfo {
  id: number;
  type: 'home_assistant' | 'knx' | 'modbus' | 'mqtt' | 'simulator';
  name: string;
  state: 'connecting' | 'connected' | 'disconnected';
  /** Why there is no connection, as a code of the `error` texts. */
  error: string | null;
}

export interface LiveState {
  /** False while the server is out of reach: nothing shown is certain then. */
  online: boolean;
  drivers: DriverInfo[];
  datapoints: Datapoint[];
  points: Map<number, Datapoint>;
  /** Counts full updates, which the server also sends after datapoints changed. */
  generation: number;
}

type ServerMessage =
  | { type: 'snapshot'; drivers: DriverInfo[]; datapoints: Datapoint[] }
  | { type: 'drivers'; drivers: DriverInfo[] }
  | { type: 'values'; values: (Reading & { id: number })[] }
  | { type: 'result'; id: number; error: string | null }
  | { type: 'ping' };

const SIGNED_OUT = 4401;
// The server sends a ping every 15 seconds.
const SILENCE_MS = 40_000;
const ANSWER_MS = 10_000;
const RETRY_MS = [500, 1000, 2000, 5000, 10_000];

interface Waiting {
  resolve: () => void;
  reject: (error: ApiError) => void;
  timer: ReturnType<typeof setTimeout>;
}

/** Keeps one connection open and mirrors what the server reports. It never guesses a value. */
export class LiveClient {
  private state: LiveState = {
    online: false,
    drivers: [],
    datapoints: [],
    points: new Map(),
    generation: 0,
  };
  private socket: WebSocket | null = null;
  private listeners = new Set<() => void>();
  private waiting = new Map<number, Waiting>();
  private nextId = 1;
  private failures = 0;
  private closed = false;
  private retry: ReturnType<typeof setTimeout> | undefined;
  private silence: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly onSignedOut: () => void) {}

  getState = () => this.state;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  open() {
    this.closed = false;
    const url = new URL('/api/live', window.location.href);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = new WebSocket(url);
    this.socket = socket;
    this.watchSilence();
    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      this.watchSilence();
      this.receive(JSON.parse(String(event.data)) as ServerMessage);
    };
    socket.onclose = (event) => {
      if (this.socket === socket) this.lost(event.code === SIGNED_OUT);
    };
  }

  close() {
    this.closed = true;
    const socket = this.socket;
    this.lost(false);
    socket?.close();
  }

  /** Resolves when the command was handed to the bus. The new status arrives separately. */
  write(datapoint: number, value: Value): Promise<void> {
    const socket = this.socket;
    if (!this.state.online || !socket) return Promise.reject(new ApiError('offline'));
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.waiting.delete(id);
        reject(new ApiError('no_answer'));
      }, ANSWER_MS);
      this.waiting.set(id, { resolve, reject, timer });
      socket.send(JSON.stringify({ type: 'write', id, datapoint, value }));
    });
  }

  private receive(message: ServerMessage) {
    switch (message.type) {
      case 'snapshot':
        this.failures = 0;
        this.update({
          online: true,
          drivers: message.drivers,
          datapoints: message.datapoints,
          generation: this.state.generation + 1,
        });
        break;
      case 'drivers':
        this.update({ drivers: message.drivers });
        break;
      case 'values': {
        const changed = new Map(message.values.map((value) => [value.id, value]));
        this.update({
          datapoints: this.state.datapoints.map((point) => ({
            ...point,
            ...changed.get(point.id),
          })),
        });
        break;
      }
      case 'result': {
        const command = this.waiting.get(message.id);
        if (!command) return;
        this.waiting.delete(message.id);
        clearTimeout(command.timer);
        if (message.error) command.reject(new ApiError(message.error));
        else command.resolve();
      }
    }
  }

  private lost(signedOut: boolean) {
    this.socket = null;
    clearTimeout(this.silence);
    clearTimeout(this.retry);
    for (const command of this.waiting.values()) {
      clearTimeout(command.timer);
      command.reject(new ApiError('no_answer'));
    }
    this.waiting.clear();
    this.update({ online: false });
    if (signedOut) {
      this.onSignedOut();
    } else if (!this.closed) {
      const delay = RETRY_MS[Math.min(this.failures, RETRY_MS.length - 1)];
      this.failures += 1;
      this.retry = setTimeout(() => this.open(), delay);
    }
  }

  private watchSilence() {
    clearTimeout(this.silence);
    this.silence = setTimeout(() => {
      // A dead Wi-Fi link does not close the socket for minutes.
      const socket = this.socket;
      this.lost(false);
      socket?.close();
    }, SILENCE_MS);
  }

  private update(change: Partial<LiveState>) {
    this.state = { ...this.state, ...change };
    if (change.datapoints) {
      this.state.points = new Map(change.datapoints.map((point) => [point.id, point]));
    }
    for (const listener of this.listeners) listener();
  }
}

const LiveContext = createContext<LiveClient | null>(null);

export function LiveProvider(props: { onSignedOut: () => void; children: ReactNode }) {
  const signedOut = useRef(props.onSignedOut);
  signedOut.current = props.onSignedOut;
  const [client] = useState(() => new LiveClient(() => signedOut.current()));
  useEffect(() => {
    client.open();
    return () => client.close();
  }, [client]);
  return <LiveContext value={client}>{props.children}</LiveContext>;
}

export function useLive() {
  const client = useContext(LiveContext);
  if (!client) throw new Error('useLive needs a LiveProvider');
  const state = useSyncExternalStore(client.subscribe, client.getState);
  return { ...state, write: (id: number, value: Value) => client.write(id, value) };
}
