import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ErrorText } from '../errors';
import { formatValue } from '../i18n';
import { type Datapoint, MODES, useLive, type Value, type ValueType } from '../live';

/** Raw view of all datapoints. Rooms and tiles with proper controls build on devices later. */
export function DatapointList({ datapoints }: { datapoints: Datapoint[] }) {
  return (
    <ul className="datapoints">
      {datapoints.map((point) => (
        <li key={point.id}>
          <span id={`point-${point.id}`}>{point.name}</span>
          {point.writable && <Command point={point} />}
          {point.readable && <Status point={point} />}
        </li>
      ))}
    </ul>
  );
}

export function Status({ point }: { point: Datapoint }) {
  const { t } = useTranslation();
  const { online } = useLive();
  const value = formatValue(point.value, point.value_type, point.unit);
  if (point.state === 'unknown') {
    return <span className="reading uncertain">{t('live.unknown')}</span>;
  }
  if (!online || point.state === 'stale') {
    return <span className="reading uncertain">{t('live.stale', { value })}</span>;
  }
  return <strong className="reading">{value}</strong>;
}

const BUTTONS: Partial<Record<ValueType, boolean[]>> = {
  switch: [true, false],
  up_down: [false, true],
  open_closed: [true, false],
  trigger: [true],
};
const TEXTS: ValueType[] = ['text', 'color', 'color_white', 'mode'];
const LIMITS: Partial<Record<ValueType, [number, number]>> = {
  percent: [0, 100],
  kelvin: [1000, 20_000],
  scene: [1, 64],
};

export function Command({ point }: { point: Datapoint }) {
  const { t } = useTranslation();
  const { write } = useLive();
  const [progress, setProgress] = useState<'idle' | 'sending' | 'sent'>('idle');
  const [error, setError] = useState<unknown>(null);
  const [draft, setDraft] = useState('');

  async function send(value: Value) {
    setProgress('sending');
    setError(null);
    try {
      await write(point.id, value);
      setProgress('sent');
    } catch (caught) {
      setError(caught);
      setProgress('idle');
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(isText ? draft : Number(draft));
  }

  const isText = TEXTS.includes(point.value_type);
  const [low, high] = LIMITS[point.value_type] ?? [];
  const buttons = BUTTONS[point.value_type];
  return (
    <div className="command">
      {buttons ? (
        // biome-ignore lint/a11y/useSemanticElements: a fieldset brings a border and legend
        <div role="group" aria-labelledby={`point-${point.id}`} className="actions">
          {buttons.map((value) => (
            <button
              key={String(value)}
              type="button"
              disabled={progress === 'sending'}
              onClick={() => void send(value)}
            >
              {t(`command.${point.value_type}.${value}`)}
            </button>
          ))}
        </div>
      ) : (
        <form className="actions" onSubmit={submit}>
          <input
            aria-labelledby={`point-${point.id}`}
            type={isText ? 'text' : 'number'}
            list={point.value_type === 'mode' ? 'modes' : undefined}
            placeholder={point.value_type.startsWith('color') ? '#ff8000' : undefined}
            min={low}
            max={high}
            step="any"
            required
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          {point.value_type === 'mode' && (
            <datalist id="modes">
              {MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {t(`mode.${mode}`)}
                </option>
              ))}
            </datalist>
          )}
          <span>{point.unit}</span>
          <button type="submit" disabled={progress === 'sending'}>
            {t('command.send')}
          </button>
        </form>
      )}
      {progress !== 'idle' && <span className="hint">{t(`command.${progress}`)}</span>}
      <ErrorText error={error} />
    </div>
  );
}
