import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { type Datapoint, LiveProvider, useLive } from './live';
import { DatapointList } from './views/DatapointList';

class FakeSocket {
  static all: FakeSocket[] = [];
  readonly sent: { type: string; id: number; datapoint: number; value: unknown }[] = [];
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  constructor(readonly url: URL) {
    FakeSocket.all.push(this);
  }
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {}
  push(message: unknown) {
    act(() => this.onmessage?.({ data: JSON.stringify(message) }));
  }
  drop(code = 1006) {
    act(() => this.onclose?.({ code }));
  }
}

const base = { driver_id: 1, reported_at: null, unit: null };
const command: Datapoint = {
  ...base,
  id: 1,
  name: 'Licht: Schalten',
  value_type: 'switch',
  readable: false,
  writable: true,
  value: null,
  state: 'unknown',
};
const status: Datapoint = {
  ...base,
  id: 2,
  name: 'Licht: Status',
  value_type: 'switch',
  readable: true,
  writable: false,
  value: false,
  state: 'current',
};
const snapshot = {
  type: 'snapshot',
  drivers: [{ id: 1, type: 'simulator', name: 'Simulator', state: 'connected', error: null }],
  datapoints: [command, status],
};

function List() {
  return <DatapointList datapoints={useLive().datapoints} />;
}

const onSignedOut = vi.fn();

function open(): FakeSocket {
  render(
    <LiveProvider onSignedOut={onSignedOut}>
      <List />
    </LiveProvider>,
  );
  const socket = latest();
  socket.push(snapshot);
  return socket;
}

function latest(): FakeSocket {
  const socket = FakeSocket.all.at(-1);
  if (!socket) throw new Error('no socket');
  return socket;
}

const statusText = () => {
  const row = screen.getByText('Licht: Status').closest('li');
  if (!row) throw new Error('no status row');
  return within(row).getByText(/Ein|Aus|unbek/);
};

function lastSent(socket: FakeSocket) {
  const message = socket.sent.at(-1);
  if (!message) throw new Error('nothing sent');
  return message;
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeSocket.all = [];
  onSignedOut.mockClear();
  vi.stubGlobal('WebSocket', FakeSocket);
});

afterEach(() => {
  vi.useRealTimers();
});

test('only a report changes the status, not the sent command', async () => {
  const socket = open();
  fireEvent.click(screen.getByRole('button', { name: 'Ein' }));
  const sent = lastSent(socket);
  expect(sent).toMatchObject({ type: 'write', datapoint: 1, value: true });
  await act(async () =>
    socket.onmessage?.({ data: `{"type":"result","id":${sent.id},"error":null}` }),
  );
  expect(screen.getByText('Befehl gesendet')).toBeTruthy();
  expect(statusText().textContent).toBe('Aus');

  socket.push({ type: 'values', values: [{ id: 2, value: true, state: 'current' }] });
  expect(statusText().textContent).toBe('Ein');
});

test('a lost server marks values as old, refuses commands and reconnects', async () => {
  const socket = open();
  socket.drop();
  expect(statusText().textContent).toBe('Veraltet, zuletzt Aus');
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Ein' })));
  expect(screen.getByRole('alert').textContent).toContain('Nicht gesendet');

  await act(async () => vi.advanceTimersByTime(500));
  const next = latest();
  expect(next).not.toBe(socket);
  next.push(snapshot);
  expect(statusText().textContent).toBe('Aus');
  expect(next.sent).toEqual([]);
});

test('silence counts as a lost connection', async () => {
  open();
  await act(async () => vi.advanceTimersByTime(40_000));
  expect(statusText().textContent).toBe('Veraltet, zuletzt Aus');
});

test('unknown and stale values are named', () => {
  const socket = open();
  socket.push({ type: 'values', values: [{ id: 2, value: true, state: 'stale' }] });
  expect(statusText().textContent).toBe('Veraltet, zuletzt Ein');
  socket.push({ type: 'values', values: [{ id: 2, value: null, state: 'unknown' }] });
  expect(statusText().textContent).toBe('Status unbekannt');
});

test('a refused command says why', async () => {
  const socket = open();
  fireEvent.click(screen.getByRole('button', { name: 'Aus' }));
  const { id } = lastSent(socket);
  await act(async () =>
    socket.onmessage?.({ data: `{"type":"result","id":${id},"error":"not_connected"}` }),
  );
  expect(screen.getByRole('alert').textContent).toContain('Verbindung ist unterbrochen');
});

test('a signed out session does not reconnect', async () => {
  open().drop(4401);
  expect(onSignedOut).toHaveBeenCalledOnce();
  await act(async () => vi.advanceTimersByTime(60_000));
  expect(FakeSocket.all).toHaveLength(1);
});
