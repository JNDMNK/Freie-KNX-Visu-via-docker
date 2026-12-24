import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { App } from './App';

type Answer = { status?: number; body: unknown; headers?: Record<string, string> };

function stubApi(answers: Record<string, Answer>) {
  const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
    const answer = answers[`${init.method} ${url}`];
    if (!answer) throw new TypeError('offline');
    return new Response(JSON.stringify(answer.body), {
      status: answer.status ?? 200,
      headers: answer.headers,
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const signedOut = { setup_required: false, user: null, version: null };

test('setup checks the password before sending it', async () => {
  const fetchMock = stubApi({
    'GET /api/session': { body: { ...signedOut, setup_required: true } },
  });
  render(<App />);
  fireEvent.change(await screen.findByLabelText('Benutzername'), { target: { value: 'Jan' } });
  fireEvent.change(screen.getByLabelText('Passwort'), { target: { value: 'kurz' } });
  fireEvent.click(screen.getByRole('button', { name: 'Konto anlegen' }));
  expect(screen.getByRole('alert').textContent).toContain('mindestens 10 Zeichen');

  fireEvent.change(screen.getByLabelText('Passwort'), { target: { value: 'lang genug 1' } });
  fireEvent.click(screen.getByRole('button', { name: 'Konto anlegen' }));
  expect(screen.getByRole('alert').textContent).toContain('stimmen nicht überein');
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

test('a blocked login says how long to wait', async () => {
  stubApi({
    'GET /api/session': { body: signedOut },
    'POST /api/login': {
      status: 429,
      body: { detail: 'too_many_attempts' },
      headers: { 'Retry-After': '601' },
    },
  });
  render(<App />);
  fireEvent.change(await screen.findByLabelText('Benutzername'), { target: { value: 'Jan' } });
  fireEvent.click(screen.getByRole('button', { name: 'Anmelden' }));
  expect((await screen.findByRole('alert')).textContent).toContain('11 Minuten');
});

test('an unreachable server is reported, not hidden', async () => {
  stubApi({});
  render(<App />);
  expect((await screen.findByRole('alert')).textContent).toContain('nicht erreichbar');
});

test('users without admin rights see no admin tools', async () => {
  stubApi({
    'GET /api/session': {
      body: { setup_required: false, user: { username: 'Mia', role: 'user' }, version: '0.1.0' },
    },
  });
  render(<App />);
  await screen.findByText('Hallo Mia');
  expect(screen.queryByText('Panel-Tests')).toBeNull();
});
