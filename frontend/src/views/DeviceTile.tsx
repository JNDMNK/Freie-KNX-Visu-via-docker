import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Device } from '../api';
import { useCommand } from '../command';
import { ErrorText } from '../errors';
import { point, statusOf, toggle } from '../home';
import { Icon, iconFor } from '../icons';
import { useLive } from '../live';
import { Dialog } from './Dialog';

type Command = ReturnType<typeof useCommand>;

export function DeviceTile({ device }: { device: Device }) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const command = useCommand(device);
  const [open, setOpen] = useState(false);
  const status = statusOf(device, points, online);
  const next = toggle(device, points, online);
  const icon = iconFor(device.kind, status.active);
  const shown = command.phase === 'pending' ? t('device.pending') : status.text;
  const showsDetails = open || Boolean(command.asking);

  return (
    <li className={`tile ${status.active ? 'active' : ''} ${status.state}`} data-kind={device.kind}>
      {next ? (
        <button
          type="button"
          className="tile-icon"
          aria-label={t('device.toggle', { name: device.name })}
          aria-pressed={status.active ?? undefined}
          onClick={() => command.send(next.slot, next.value)}
        >
          <Icon name={icon} />
        </button>
      ) : (
        <span className="tile-icon">
          <Icon name={icon} />
        </span>
      )}
      <button type="button" className="tile-text" onClick={() => setOpen(true)}>
        <strong>{device.name}</strong>
        <span>{shown}</span>
        {command.phase === 'silent' && <span>{t('device.silent')}</span>}
      </button>
      {!showsDetails && <ErrorText error={command.error} />}
      {showsDetails && (
        <DeviceDialog
          device={device}
          command={command}
          onClose={() => {
            command.cancel();
            setOpen(false);
          }}
        />
      )}
    </li>
  );
}

interface DialogProps {
  device: Device;
  command: Command;
  onClose: () => void;
}

/** Everything a device can do. Tiles and map symbols open the same one. */
export function DeviceDialog({ device, command, onClose }: DialogProps) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const pending = command.phase === 'pending';
  return (
    <Dialog title={device.name} onClose={onClose}>
      <p className="status" role="status">
        {pending ? t('device.pending') : statusOf(device, points, online).text}
        {command.phase === 'silent' && ` · ${t('device.silent')}`}
      </p>
      {command.asking ? (
        <>
          <p>{t('device.confirm')}</p>
          <div className="actions">
            <button type="button" onClick={command.confirm}>
              {t('device.yes')}
            </button>
            <button type="button" className="quiet" onClick={command.cancel}>
              {t('common.cancel')}
            </button>
          </div>
        </>
      ) : (
        <Controls device={device} command={command} />
      )}
      <ErrorText error={command.error} />
    </Dialog>
  );
}

function Controls({ device, command }: { device: Device; command: Command }) {
  const { t } = useTranslation();
  const has = (slot: string) => slot in device.slots;
  const button = (slot: string, value: boolean, text: string) => (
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
      {['brightness', 'position', 'slat'].filter(has).map((slot) => (
        <Slider key={slot} device={device} slot={slot} command={command} />
      ))}
    </div>
  );
}

const STEP_KEYS = /^(Arrow|Page|Home|End)/;

function Slider({ device, slot, command }: { device: Device; slot: string; command: Command }) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const [draft, setDraft] = useState<number | null>(null);
  const status = point(device, `${slot}_status`, points);
  const certain = online && status?.state === 'current';
  const reported = status && status.state !== 'unknown' ? Number(status.value) : null;

  function release() {
    if (draft === null) return;
    command.send(slot, draft);
    setDraft(null); // back to what the bus says
  }

  return (
    <label className={`slider ${certain || draft !== null ? '' : 'uncertain'}`}>
      <span>
        {t(`device.${slot}`)}
        <span>
          {draft === null && reported === null
            ? t('live.unknown')
            : `${Math.round(draft ?? reported ?? 0)} %`}
        </span>
      </span>
      <input
        type="range"
        min={0}
        max={100}
        value={draft ?? reported ?? 0}
        style={{ '--fill': `${draft ?? reported ?? 0}%` } as React.CSSProperties}
        onChange={(event) => setDraft(Number(event.target.value))}
        onPointerUp={release}
        onPointerCancel={() => setDraft(null)}
        onKeyUp={(event) => STEP_KEYS.test(event.key) && release()}
      />
    </label>
  );
}
