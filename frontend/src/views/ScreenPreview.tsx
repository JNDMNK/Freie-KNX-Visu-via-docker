import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Screen, ScreenClass } from '../api';
import { Dialog } from './Dialog';

const SIZES: Record<string, { size: [number, number]; screen: Screen }> = {
  pc: { size: [1440, 900], screen: 'pc' },
  tablet: { size: [820, 1180], screen: 'tablet' },
  tabletWide: { size: [1180, 820], screen: 'tablet' },
  phone: { size: [390, 844], screen: 'phone' },
  g1: { size: [800, 1280], screen: 'tablet' },
  g1Small: { size: [480, 800], screen: 'phone' },
};
const ROOM = { width: 720, height: 560 };

interface Props {
  /** The page to show, `/vorschau/3`, and which view, if not everything. */
  page: string;
  view?: number;
  first?: ScreenClass;
  hint: string;
  onClose: () => void;
}

/** The real page in the size of the chosen screen. Nothing in it can be operated. */
export function ScreenPreview({ page, view, first = 'phone', hint, onClose }: Props) {
  const { t } = useTranslation();
  const [name, setName] = useState<string>(first === 'panel' ? 'g1' : first);
  const { size, screen } = SIZES[name] ?? (SIZES.phone as (typeof SIZES)[string]);
  const [width, height] = size;
  const room = { ...ROOM, width: Math.min(ROOM.width, window.innerWidth - 48) };
  const scale = Math.min(1, room.width / width, room.height / height);
  const address = new URLSearchParams({ vorschau: '', klasse: screen });
  if (view !== undefined) address.set('ansicht', String(view));
  // A view has real panel pages. The draft of a plan is shown in the shape of the panel only.
  const isPanel = name.startsWith('g1');
  const source =
    isPanel && view !== undefined ? `/api/admin/panels/preview/${view}` : `/?${address}#${page}`;
  return (
    <Dialog title={t('preview.title')} onClose={onClose} wide>
      <label>
        <span className="unseen">{t('preview.screen')}</span>
        <select value={name} onChange={(event) => setName(event.target.value)}>
          {Object.entries(SIZES).map(([key, item]) => (
            <option key={key} value={key}>
              {t(`preview.screens.${key}`)} ({item.size.join(' × ')})
            </option>
          ))}
        </select>
      </label>
      <div className="preview" style={{ width: width * scale, height: height * scale }}>
        <iframe
          key={source}
          title={t(`preview.screens.${name}`)}
          src={source}
          inert
          style={{ width, height, transform: `scale(${scale})` }}
        />
      </div>
      <p className="hint">{isPanel && view === undefined ? t('preview.panelHint') : hint}</p>
    </Dialog>
  );
}
