import { useTranslation } from 'react-i18next';
import type { PlanSymbol } from '../api';
import { CHOICES } from '../icons';

interface Props {
  selected: PlanSymbol[];
  /** `group` names the setting, so moving a slider is one step to undo. */
  onChange: (patch: Partial<PlanSymbol>, group: string) => void;
}

const LABELS = ['none', 'name', 'status', 'both'] as const;

/** Changes all chosen symbols at once and shows the values of the first one. */
export function SymbolSettings({ selected, onChange }: Props) {
  const { t } = useTranslation();
  const [symbol] = selected;
  if (!symbol) return null;
  const range = (
    key: 'size' | 'rotation',
    min: number,
    max: number,
    unit: number,
    sign: string,
  ) => (
    <label>
      <span className="setting">
        {t(`editor.${key}`)}
        <span className="hint">
          {Math.round(symbol[key] * unit * 10) / 10} {sign}
        </span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={key === 'size' ? 0.5 : 5}
        value={symbol[key] * unit}
        onChange={(event) => onChange({ [key]: Number(event.target.value) / unit }, key)}
      />
    </label>
  );
  const color = (key: 'color_on' | 'color_off', text: string, standard: string) => (
    <div className="setting">
      <label className="switch">
        <input
          type="color"
          value={symbol[key] ?? standard}
          onChange={(event) => onChange({ [key]: event.target.value.toLowerCase() }, key)}
        />
        {t(text)}
      </label>
      {symbol[key] && (
        <button type="button" className="quiet" onClick={() => onChange({ [key]: null }, key)}>
          {t('editor.standard')}
        </button>
      )}
    </div>
  );
  return (
    <>
      <h3>{t('editor.selected', { count: selected.length })}</h3>
      {range('size', 1.5, 20, 100, '%')}
      {range('rotation', 0, 355, 1, '°')}
      <label>
        {t('editor.icon')}
        <select
          value={symbol.icon ?? ''}
          onChange={(event) => onChange({ icon: event.target.value || null }, 'icon')}
        >
          <option value="">{t('editor.automatic')}</option>
          {CHOICES.map((name) => (
            <option key={name} value={name}>
              {t(`icon.${name}`)}
            </option>
          ))}
        </select>
      </label>
      <label>
        {t('editor.label')}
        <select
          value={symbol.label}
          onChange={(event) =>
            onChange({ label: event.target.value as PlanSymbol['label'] }, 'label')
          }
        >
          {LABELS.map((name) => (
            <option key={name} value={name}>
              {t(`editor.labels.${name}`)}
            </option>
          ))}
        </select>
      </label>
      <label>
        {t('editor.text')}
        <input
          maxLength={100}
          value={symbol.text}
          onChange={(event) => onChange({ text: event.target.value }, 'text')}
        />
      </label>
      {color('color_on', 'editor.colorOn', '#ffcf5c')}
      {color('color_off', 'editor.colorOff', '#ffffff')}
    </>
  );
}
