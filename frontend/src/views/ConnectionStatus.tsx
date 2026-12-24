import { useTranslation } from 'react-i18next';
import { type DriverInfo, useLive } from '../live';

export function ConnectionStatus({ driver }: { driver: DriverInfo }) {
  const { t } = useTranslation();
  const { online } = useLive();
  const state = online ? driver.state : 'unknown';
  return (
    <div role="status" className={`connection ${state}`}>
      {t(`live.driver.${state}`, { name: driver.name })}
      {online && driver.error && (
        <p>{t(`error.${driver.error}`, { defaultValue: t('error.knx_failed') })}</p>
      )}
    </div>
  );
}
