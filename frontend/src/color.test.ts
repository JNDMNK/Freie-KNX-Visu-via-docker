import { expect, test } from 'vitest';
import { COLORS, presets, readColor, shownColor, writeColor } from './color';

test('colors survive reading and writing', () => {
  for (const color of [...Object.values(COLORS), '#000000', '#123456', '#7f8081']) {
    expect(writeColor(readColor(color), false)).toBe(color);
    expect(writeColor(readColor(`${color}40`), true)).toBe(`${color}40`);
  }
  expect(readColor('#00ff00')).toEqual({ hue: 120, saturation: 1, value: 1, white: 0 });
});

test('white uses the white channel where there is one', () => {
  expect(Object.fromEntries(presets(true)).white).toBe('#000000ff');
  expect(Object.fromEntries(presets(true)).red).toBe('#ff000000');
  expect(shownColor('#000000ff')).toBe('rgb(255 255 255)');
  expect(shownColor('#ff0000')).toBe('rgb(255 0 0)');
});
