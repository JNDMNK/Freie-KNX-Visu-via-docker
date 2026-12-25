import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Plan } from '../api';
import { Dialog } from './Dialog';

const SCREENS = {
  pc: [1440, 900],
  tablet: [820, 1180],
  tabletWide: [1180, 820],
  phone: [390, 844],
  g1: [800, 1280],
  g1Small: [480, 800],
} as const;
type Screen = keyof typeof SCREENS;
const ROOM = { width: 720, height: 560 };

/** The real page with the draft, in the size of the chosen screen. */
export function PlanPreview({ plan, onClose }: { plan: Plan; onClose: () => void }) {
  const { t } = useTranslation();
  const [screen, setScreen] = useState<Screen>('phone');
  const [width, height] = SCREENS[screen];
  const room = { ...ROOM, width: Math.min(ROOM.width, window.innerWidth - 48) };
  const scale = Math.min(1, room.width / width, room.height / height);
  return (
    <Dialog title={t('editor.preview')} onClose={onClose} wide>
      <label>
        <span className="unseen">{t('editor.preview')}</span>
        <select value={screen} onChange={(event) => setScreen(event.target.value as Screen)}>
          {Object.entries(SCREENS).map(([name, size]) => (
            <option key={name} value={name}>
              {t(`editor.screens.${name}`)} ({size.join(' × ')})
            </option>
          ))}
        </select>
      </label>
      <div className="preview" style={{ width: width * scale, height: height * scale }}>
        <iframe
          title={t(`editor.screens.${screen}`)}
          src={`/?vorschau#/vorschau/${plan.id}`}
          inert
          style={{ width, height, transform: `scale(${scale})` }}
        />
      </div>
      <p className="hint">
        {t(screen.startsWith('g1') ? 'editor.panelHint' : 'editor.previewHint')}
      </p>
    </Dialog>
  );
}
