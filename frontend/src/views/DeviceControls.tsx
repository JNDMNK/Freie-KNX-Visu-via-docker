import { type CSSProperties, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Device } from '../api';
import { type Color, presets, readColor, shownColor, writeColor } from '../color';
import type { useCommand } from '../command';
import { point } from '../home';
import { formatNumber } from '../i18n';
import { MODES, useLive, type Value } from '../live';

type Command = ReturnType<typeof useCommand>;

interface Props {
  device: Device;
  command: Command;
}

// The usual range of white lamps. The bus takes more, but no lamp gets warmer or colder.
const KELVIN = { low: 2000, high: 6500, step: 50 };
// The same in `panel.js`.
const DEGREES = { low: 5, high: 35, step: 0.5 };
const SETTLE_MS = 900;
const RAINBOW = `linear-gradient(to right, ${[0, 60, 120, 180, 240, 300, 360]
  .map((hue) => `hsl(${hue} 100% 50%)`)
  .join(', ')})`;
const WARM_TO_COLD = 'linear-gradient(to right, #ff9329, #ffd6aa, #ffffff, #d6e4ff)';

export function Controls({ device, command }: Props) {
  const { t } = useTranslation();
  const has = (slot: string) => slot in device.slots;
  const button = (slot: string, value: Value, text: string) => (
    <button type="button" onClick={() => command.send(slot, value)}>
      {text}
    </button>
  );
  return (
    <div className="controls">
      {has('switch') && (
        <div className="segments">
          {button('switch', true, t('command.switch.true'))}
          {button('switch', false, t('command.switch.false'))}
        </div>
      )}
      {(has('move') || has('stop')) && (
        <div className="segments">
          {has('move') && button('move', false, t('command.up_down.false'))}
          {has('stop') && button('stop', true, t('device.stop'))}
          {has('move') && button('move', true, t('command.up_down.true'))}
        </div>
      )}
      {has('scene') && device.number !== null && (
        <div className="segments">{button('scene', device.number, t('device.ready.scene'))}</div>
      )}
      {has('press') && (
        <div className="segments">
          {button('press', !device.inverted, t('device.ready.button'))}
        </div>
      )}
      {has('setpoint') && <Setpoint device={device} command={command} />}
      {has('mode') && <ModeChoice device={device} command={command} />}
      {['brightness', 'position', 'slat'].filter(has).map((slot) => (
        <SlotSlider key={slot} device={device} slot={slot} command={command} />
      ))}
      {has('color') && <ColorControl device={device} command={command} />}
      {has('color_temperature') && (
        <SlotSlider
          device={device}
          slot="color_temperature"
          command={command}
          range={KELVIN}
          unit="K"
          track={WARM_TO_COLD}
        />
      )}
    </div>
  );
}

/** What the bus reported for a slot, or null. */
function useReported(device: Device, slot: string) {
  const { points, online } = useLive();
  const status = point(device, `${slot}_status`, points);
  return {
    certain: online && status?.state === 'current',
    value: status && status.state !== 'unknown' ? status.value : null,
  };
}

const STEP_KEYS = /^(Arrow|Page|Home|End)/;

interface SliderProps {
  label: string;
  /** What the bus reported. */
  value: number | null;
  certain: boolean;
  range?: { low: number; high: number; step: number };
  unit?: string;
  /** Shown behind the thumb instead of the filled part. */
  track?: string;
  onRelease: (value: number) => void;
}

/** Sends when it is released, then shows what the bus says again. */
export function Slider({
  label,
  value,
  certain,
  range = { low: 0, high: 100, step: 1 },
  unit = '%',
  track,
  onRelease,
}: SliderProps) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState<number | null>(null);
  const shown = draft ?? value ?? range.low;
  const fill = ((shown - range.low) / (range.high - range.low)) * 100;

  function release() {
    if (draft === null) return;
    onRelease(draft);
    setDraft(null);
  }

  return (
    <label className={`slider ${certain || draft !== null ? '' : 'uncertain'}`}>
      <span>
        {label}
        <span>
          {draft === null && value === null ? t('live.unknown') : `${formatNumber(shown)} ${unit}`}
        </span>
      </span>
      <input
        type="range"
        min={range.low}
        max={range.high}
        step={range.step}
        value={shown}
        style={{ '--fill': `${fill}%`, ...(track ? { '--track': track } : {}) } as CSSProperties}
        onChange={(event) => setDraft(Number(event.target.value))}
        onPointerUp={release}
        onPointerCancel={() => setDraft(null)}
        onKeyUp={(event) => STEP_KEYS.test(event.key) && release()}
      />
    </label>
  );
}

function SlotSlider({
  device,
  slot,
  command,
  ...more
}: Props & { slot: string } & Pick<SliderProps, 'range' | 'unit' | 'track'>) {
  const { t } = useTranslation();
  const { certain, value } = useReported(device, slot);
  return (
    <Slider
      {...more}
      label={t(`device.${slot}`)}
      certain={certain}
      value={value === null ? null : Number(value)}
      onRelease={(wanted) => command.send(slot, wanted)}
    />
  );
}

/** Several taps in a row become one command. */
function Setpoint({ device, command }: Props) {
  const { t } = useTranslation();
  const { certain, value } = useReported(device, 'setpoint');
  const [draft, setDraft] = useState<number | null>(null);
  const send = useRef(command.send);
  send.current = command.send;
  useEffect(() => {
    if (draft === null) return;
    const timer = setTimeout(() => {
      setDraft(null);
      send.current('setpoint', draft);
    }, SETTLE_MS);
    return () => clearTimeout(timer);
  }, [draft]);

  const now = draft ?? (certain && value !== null ? Number(value) : null);
  const step = (change: number, name: string, sign: string) => (
    <button
      type="button"
      aria-label={t(name)}
      disabled={now === null}
      onClick={() =>
        now !== null && setDraft(Math.max(DEGREES.low, Math.min(DEGREES.high, now + change)))
      }
    >
      {sign}
    </button>
  );
  return (
    <div className="setpoint">
      <Slider
        label={t('device.setpoint')}
        certain={certain || draft !== null}
        value={draft ?? (value === null ? null : Number(value))}
        range={DEGREES}
        unit="°C"
        onRelease={(wanted) => {
          setDraft(null);
          command.send('setpoint', wanted);
        }}
      />
      <div className="segments">
        {step(-DEGREES.step, 'device.colder', '−')}
        {step(DEGREES.step, 'device.warmer', '+')}
      </div>
    </div>
  );
}

function ModeChoice({ device, command }: Props) {
  const { t } = useTranslation();
  const { certain, value } = useReported(device, 'mode');
  return (
    <fieldset>
      <legend>{t('device.mode')}</legend>
      <div className="choice">
        {MODES.map((mode) => (
          <button
            key={mode}
            type="button"
            aria-pressed={certain && value === mode}
            onClick={() => command.send('mode', mode)}
          >
            {t(`mode.${mode}`)}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function ColorControl({ device, command }: Props) {
  const { t } = useTranslation();
  const { points } = useLive();
  const { certain, value } = useReported(device, 'color');
  const hasWhite = point(device, 'color', points)?.value_type === 'color_white';
  const reported = typeof value === 'string' ? value : null;
  const color = reported ? readColor(reported) : null;
  const hasBrightness = 'brightness' in device.slots;

  function change(part: Partial<Color>) {
    const base = color ?? { hue: 0, saturation: 1, value: 1, white: 0 };
    const wanted = { ...base, ...part };
    // A black lamp has no color to change, and white no hue.
    if (wanted.value === 0 && part.value === undefined && part.white === undefined)
      wanted.value = 1;
    if (part.hue !== undefined && wanted.saturation < 0.05) wanted.saturation = 1;
    command.send('color', writeColor(wanted, hasWhite));
  }

  const share = (part: 'saturation' | 'value' | 'white', track?: string) => (
    <Slider
      label={t(`device.${part}`)}
      certain={certain}
      value={color && Math.round(color[part] * 100)}
      track={track}
      onRelease={(wanted) => change({ [part]: wanted / 100 })}
    />
  );
  const hue = `hsl(${Math.round(color?.hue ?? 0)} 100% 50%)`;
  return (
    <>
      <fieldset>
        <legend>{t('device.color')}</legend>
        <div className="choice">
          {presets(hasWhite).map(([name, preset]) => (
            <button
              key={name}
              type="button"
              aria-pressed={certain && reported === preset}
              onClick={() => command.send('color', preset)}
            >
              <span className="dot" style={{ background: shownColor(preset) }} />
              {t(`color.${name}`)}
            </button>
          ))}
        </div>
      </fieldset>
      <Slider
        label={t('device.hue')}
        certain={certain}
        value={color && Math.round(color.hue)}
        range={{ low: 0, high: 359, step: 1 }}
        unit="°"
        track={RAINBOW}
        onRelease={(wanted) => change({ hue: wanted })}
      />
      {share('saturation', `linear-gradient(to right, #ffffff, ${hue})`)}
      {!hasBrightness && share('value')}
      {hasWhite && share('white')}
    </>
  );
}
