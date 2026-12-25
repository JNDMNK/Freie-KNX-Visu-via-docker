import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { parse } from 'acorn';
import { expect, test } from 'vitest';

const dir = resolve(import.meta.dirname, '../../backend/app/panel/static');
const files = readdirSync(dir);

test.each(files.filter((name) => name.endsWith('.js')))('%s is plain ES5', (name) => {
  const code = readFileSync(join(dir, name), 'utf8');
  expect(() => parse(code, { ecmaVersion: 5 })).not.toThrow();
  expect(code).not.toMatch(/\b(fetch|Promise|Object\.assign|Symbol)\s*[(.]/);
});

test.each(files.filter((name) => name.endsWith('.css')))('%s needs no modern CSS', (name) => {
  const code = readFileSync(join(dir, name), 'utf8');
  expect(code).not.toMatch(/var\(|display:\s*grid|[^-]gap:|min\(|max\(|clamp\(|:is\(|@supports/);
});

test('the panel draws the same symbols', () => {
  const copy = readFileSync(join(dir, '../icons.json'), 'utf8');
  expect(copy).toBe(readFileSync(resolve(import.meta.dirname, 'icons.json'), 'utf8'));
});
