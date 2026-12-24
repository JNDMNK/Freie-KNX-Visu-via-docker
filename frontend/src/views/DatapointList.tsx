import { type FormEvent, type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ErrorText } from '../errors';
import { formatNumber } from '../i18n';
import { type Datapoint, useLive, type Value, type ValueType } from '../live';

/** Raw view of all datapoints. Rooms and tiles with proper controls build on devices later. */
interface Props {
  datapoints: Datapoint[];
  details?: (id: number) => ReactNode;
}

export function DatapointList({ datapoints, details }: Props) {
  return (
    <ul className="datapoints">
      {datapoints.map((point) => (
        <li key={point.id}>
          <div className="grow">
            <span id={`point-${point.id}`}>{point.name}</span>
            {details?.(point.id)}
          </div>
          {point.writable && <Command point={point} />}
          {point.readable && <Status point={point} />}
        </li>
      ))}
    </ul>
  );
}

function useValueText(point: Datapoint): string {
  const { t } = useTranslation();
  const { value, unit, value_type } = point;
  if (typeof value === 'boolean') return t(`value.${value_type}.${value}`);
  if (typeof value === 'number') return `${formatNumber(value)} ${unit ?? ''}`.trim();
  return value ?? '';
}

function Status({ point }: { point: Datapoint }) {
  const { t } = useTranslation();
  const { online } = useLive();
  const value = useValueText(point);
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

function Command({ point }: { point: Datapoint }) {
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
    void send(point.value_type === 'text' ? draft : Number(draft));
  }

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
            type={point.value_type === 'text' ? 'text' : 'number'}
            min={point.value_type === 'percent' ? 0 : undefined}
            max={point.value_type === 'percent' ? 100 : undefined}
            step="any"
            required
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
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
