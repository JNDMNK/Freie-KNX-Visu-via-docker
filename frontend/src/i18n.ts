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

export function formatDate(value: string): string {
  return new Date(value).toLocaleString(i18next.language, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

export function formatTime(value: string): string {
  return new Date(value).toLocaleTimeString(i18next.language);
}

export function formatNumber(value: number): string {
  return value.toLocaleString(i18next.language, { maximumFractionDigits: 1 });
}
