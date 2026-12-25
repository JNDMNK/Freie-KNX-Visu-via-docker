import { useTranslation } from 'react-i18next';
import type { Home } from '../api';

interface Props {
  home: Home;
  isAdmin: boolean;
  onView: (id: number | null) => void;
  compact?: boolean;
}

/** Only for those who have a choice. Admins may also look at everything. */
export function ViewChoice({ home, isAdmin, onView, compact = false }: Props) {
  const { t } = useTranslation();
  if (home.views.length < (isAdmin ? 1 : 2)) return null;
  return (
    <label className="view-choice">
      <span className={compact ? 'unseen' : ''}>{t('home.view')}</span>
      <select
        value={home.view ?? ''}
        onChange={(event) => onView(Number(event.target.value) || null)}
      >
        {isAdmin && <option value="">{t('home.everything')}</option>}
        {home.views.map((view) => (
          <option key={view.id} value={view.id}>
            {view.name}
          </option>
        ))}
      </select>
    </label>
  );
}
