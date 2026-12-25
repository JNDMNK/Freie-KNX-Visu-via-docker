import { expect, test } from 'vitest';
import { nginxConfig, splitAddress } from './proxy';

test('understands the address of the server', () => {
  expect(splitAddress('192.168.1.10:3004')).toEqual({ host: '192.168.1.10', port: 3004 });
  expect(splitAddress(' http://tower.local:8080/ ')).toEqual({ host: 'tower.local', port: 8080 });
  expect(splitAddress('192.168.1.10')).toEqual({ host: '192.168.1.10', port: 3004 });
  for (const wrong of ['', 'a b', '1.2.3.4:99999', 'host;return 200', 'https://x.de']) {
    expect(splitAddress(wrong)).toBeNull();
  }
});

test('the file for Nginx contains everything the app needs', () => {
  const text = nginxConfig('knx.example.org', '192.168.1.10', 3004);
  for (const part of [
    'server_name knx.example.org;',
    'proxy_pass http://192.168.1.10:3004;',
    'X-Forwarded-For $proxy_add_x_forwarded_for;',
    'X-Forwarded-Proto $scheme;',
    'Upgrade $http_upgrade;',
    'location /panel {',
  ]) {
    expect(text).toContain(part);
  }
});
