import { expect, test } from 'vitest';
import { panelAddress } from './panel-address';

test('a panel never gets the address of the domain', () => {
  const local = { protocol: 'http:', origin: 'http://192.168.1.10:3004' };
  expect(panelAddress('/panel/test', local)).toBe('http://192.168.1.10:3004/panel/test');
  const domain = { protocol: 'https:', origin: 'https://knx.example.org' };
  expect(panelAddress('/panel/test', domain)).toBe('http://IP-DES-SERVERS:3004/panel/test');
});
