import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Device } from '../api';
import { shownColor } from '../color';
import { useCommand } from '../command';
import { ErrorText } from '../errors';
import { point, statusOf, toggle } from '../home';
import { Icon, iconFor } from '../icons';
import { useLive } from '../live';
import { Controls } from './DeviceControls';
import { Dialog } from './Dialog';
import { History } from './HistoryChart';

// What the server keeps a history of, see `history.py`.
const MEASURED: string[] = ['number', 'percent'];

type Command = ReturnType<typeof useCommand>;

export function DeviceTile({ device }: { device: Device }) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const command = useCommand(device);
  const [open, setOpen] = useState(false);
  const status = statusOf(device, points, online);
  const next = toggle(device, points, online);
  const icon = iconFor(device.kind, status.active);
  const shown =
    command.phase === 'pending'
      ? t('device.pending')
      : command.phase === 'sent'
        ? t('command.sent')
        : status.text;
  const showsDetails = open || Boolean(command.asking);

  return (
    <li className={`tile ${status.active ? 'active' : ''} ${status.state}`} data-kind={device.kind}>
      {next ? (
        <button
          type="button"
          className="tile-icon"
          aria-label={t(device.category === 'scene' ? 'device.start' : 'device.toggle', {
            name: device.name,
          })}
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
        <span>
          {status.color && command.phase !== 'pending' && (
            <i className="dot" style={{ background: shownColor(status.color) }} />
          )}
          {shown}
        </span>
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
        {command.phase === 'sent' && ` · ${t('command.sent')}`}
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
        <>
          <Controls device={device} command={command} />
          {MEASURED.includes(point(device, 'value', points)?.value_type ?? '') && (
            <History device={device} />
          )}
        </>
      )}
      <ErrorText error={command.error} />
    </Dialog>
  );
}
