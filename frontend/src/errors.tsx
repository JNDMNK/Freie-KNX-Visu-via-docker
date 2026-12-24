import i18next from 'i18next';
import { useTranslation } from 'react-i18next';
import { ApiError } from './api';

export function ErrorText({ error }: { error: unknown }) {
  const { t } = useTranslation();
  if (!error) return null;
  const code = error instanceof ApiError ? error.code : 'unknown';
  const minutes = error instanceof ApiError ? Math.ceil(error.retryAfter / 60) : 0;
  const key = i18next.exists(`error.${code}`) ? `error.${code}` : 'error.unknown';
  return (
    <p className="error" role="alert">
      {t(key, { minutes })}
    </p>
  );
}
