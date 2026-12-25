import i18next from 'i18next';
import { initReactI18next } from 'react-i18next';
import de from './locales/de.json';

export const DEFAULT_LANGUAGE = 'de';

void i18next.use(initReactI18next).init({
  lng: DEFAULT_LANGUAGE,
  fallbackLng: DEFAULT_LANGUAGE,
  resources: { de: { translation: de } },
  interpolation: { escapeValue: false }, // React escapes already
  initAsync: false,
});

// Of the house, as the admin set it. Until then the one of the browser.
let timeZone: string | undefined;

export function setTimeZone(name: string | null) {
  timeZone = name ?? undefined;
}

export function formatDate(value: string): string {
  return new Date(value).toLocaleString(i18next.language, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone,
  });
}

/** Down to the second, for lists of what happened. */
export function formatDateTime(value: string): string {
  return new Date(value).toLocaleString(i18next.language, {
    dateStyle: 'short',
    timeStyle: 'medium',
    timeZone,
  });
}

export function formatTime(value: string): string {
  return new Date(value).toLocaleTimeString(i18next.language, { timeZone });
}

/** Any parts of a moment in the time of the house. */
export function formatDay(value: string, options: Intl.DateTimeFormatOptions): string {
  return new Date(value).toLocaleString(i18next.language, { ...options, timeZone });
}

/** Hours and minutes. */
export function formatClock(value: string): string {
  return new Date(value).toLocaleTimeString(i18next.language, { timeStyle: 'short', timeZone });
}

/** A value of the bus in words. */
export function formatValue(
  value: boolean | number | string | null,
  type: string,
  unit: string | null,
): string {
  if (typeof value === 'boolean') return i18next.t(`value.${type}.${value}`);
  if (type === 'scene') return i18next.t('value.scene', { number: value });
  if (type === 'mode' && value) return i18next.t(`mode.${value}`);
  if (typeof value === 'number') return `${formatNumber(value)} ${unit ?? ''}`.trim();
  return value ?? '';
}

export function formatNumber(value: number, digits = 1): string {
  return value.toLocaleString(i18next.language, { maximumFractionDigits: digits });
}
