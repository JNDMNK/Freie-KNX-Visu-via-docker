import { useTranslation } from 'react-i18next';

// AGPL section 13: everyone who uses the app over the network gets the source.
const SOURCE_URL = 'https://github.com/JNDMNK/Freie-KNX-Visu-via-docker';

export function Footer({ version }: { version: string | null }) {
  const { t } = useTranslation();
  return (
    <footer>
      KNX-Visu {version}{' '}
      <a href={SOURCE_URL} target="_blank" rel="noreferrer">
        {t('app.source')}
      </a>
    </footer>
  );
}
