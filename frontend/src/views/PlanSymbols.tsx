import { type CSSProperties, type PointerEvent, type ReactNode, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { Device, Home, Plan, PlanSymbol } from '../api';
import { useCommand } from '../command';
import { ErrorText } from '../errors';
import { type Status, statusOf, toggle } from '../home';
import { Icon, iconFor } from '../icons';
import { useLive } from '../live';
import { inkOn, roomLink } from '../plans';
import { DeviceDialog } from './DeviceTile';

const LONG_PRESS_MS = 500;
const SMALLEST_PX = 34; // still readable and easy to hit when a phone shows the whole plan

export function symbolStyle(symbol: PlanSymbol, planWidth: number): CSSProperties {
  return {
    left: `${symbol.x * 100}%`,
    top: `${symbol.y * 100}%`,
    '--size': `${Math.max(SMALLEST_PX, symbol.size * planWidth)}px`,
  } as CSSProperties;
}

interface FaceProps {
  symbol: PlanSymbol;
  icon: string;
  name: string;
  status?: Status;
  pending?: boolean;
}

/** How a symbol looks. The state is always more than a color: another drawing, a mark or a text. */
export function SymbolFace({ symbol, icon, name, status, pending = false }: FaceProps) {
  const { t } = useTranslation();
  const color = status?.active ? symbol.color_on : symbol.color_off;
  const certain = status?.state === 'current' || status?.state === 'ready';
  const text = pending ? '…' : certain ? status.text : status ? t(`map.${status.state}`) : '';
  const lines = [
    ['name', 'both'].includes(symbol.label) && (symbol.text || name),
    ['status', 'both'].includes(symbol.label) && text,
  ].filter(Boolean);
  return (
    <>
      <span
        className={`face ${status?.active ? 'active' : ''} ${status?.state ?? 'link'}`}
        style={{
          rotate: `${symbol.rotation}deg`,
          ...(color && (certain || !status) ? { background: color, color: inkOn(color) } : {}),
        }}
      >
        <Icon name={iconFor(symbol.icon ?? icon, status?.active ?? null)} />
      </span>
      {pending && <span className="mark pending">…</span>}
      {!pending && status?.state === 'stale' && <span className="mark">!</span>}
      {!pending && status?.state === 'unknown' && <span className="mark">?</span>}
      {lines.length > 0 && (
        <span className="caption">
          {lines.map((line, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: name and status never change places
            <span key={index}>{line}</span>
          ))}
        </span>
      )}
    </>
  );
}

interface Props {
  plan: Plan;
  home: Home;
  planWidth: number;
}

export function PlanSymbols({ plan, home, planWidth }: Props) {
  return plan.symbols.map((symbol): ReactNode => {
    const style = symbolStyle(symbol, planWidth);
    const device = home.devices.find((item) => item.id === symbol.device_id);
    if (device)
      return <DeviceSymbol key={symbol.id} symbol={symbol} device={device} style={style} />;
    const target = linkTarget(symbol, home);
    if (!target) return null;
    return (
      <a
        key={symbol.id}
        className="symbol-place"
        style={style}
        href={target.href}
        draggable={false}
      >
        <SymbolFace symbol={symbol} icon={target.icon} name={target.name} />
        {['none', 'status'].includes(symbol.label) && (
          <span className="unseen">{symbol.text || target.name}</span>
        )}
      </a>
    );
  });
}

export function linkTarget(symbol: PlanSymbol, home: Pick<Home, 'plans' | 'spaces'>) {
  const plan = home.plans.find((item) => item.id === symbol.plan_id);
  if (plan) return { name: plan.name, icon: 'arrow', href: `#/karte/${plan.id}` };
  const space = home.spaces.find((item) => item.id === symbol.space_id);
  if (space) return { name: space.name, icon: 'room', href: roomLink(home.spaces, space.id) };
  return null;
}

interface SymbolProps {
  symbol: PlanSymbol;
  device: Device;
  style: CSSProperties;
}

/** A tap switches, a long tap or right click opens the details. Displays open them at once. */
function DeviceSymbol({ symbol, device, style }: SymbolProps) {
  const { t } = useTranslation();
  const { points, online } = useLive();
  const command = useCommand(device);
  const [open, setOpen] = useState(false);
  const press = useRef<{ timer?: ReturnType<typeof setTimeout>; x: number; y: number }>({
    x: 0,
    y: 0,
  });
  const wasLong = useRef(false);
  const status = statusOf(device, points, online);
  const next = toggle(device, points, online);
  const pending = command.phase === 'pending';
  const showsDetails = open || Boolean(command.asking);

  const release = () => clearTimeout(press.current.timer);
  function openDetails() {
    release();
    setOpen(true);
  }

  function down(event: PointerEvent) {
    wasLong.current = false;
    release();
    if (event.button !== 0) return;
    const timer = setTimeout(() => {
      wasLong.current = true;
      setOpen(true);
    }, LONG_PRESS_MS);
    press.current = { timer, x: event.clientX, y: event.clientY };
  }

  return (
    <>
      <button
        type="button"
        className="symbol-place"
        style={style}
        aria-label={`${device.name}: ${pending ? t('device.pending') : status.text}`}
        onPointerDown={down}
        onPointerMove={(event) => {
          const { x, y } = press.current;
          if (Math.hypot(event.clientX - x, event.clientY - y) > 6) release();
        }}
        onPointerUp={release}
        onPointerLeave={release}
        onPointerCancel={release}
        onContextMenu={(event) => {
          event.preventDefault();
          openDetails();
        }}
        onClick={() => {
          if (wasLong.current) {
            wasLong.current = false;
          } else if (next && !pending) {
            command.send(next.slot, next.value);
          } else {
            openDetails();
          }
        }}
      >
        <SymbolFace
          symbol={symbol}
          icon={device.kind}
          name={device.name}
          status={status}
          pending={pending}
        />
        {!pending && command.phase === 'silent' && <span className="mark">!</span>}
      </button>
      {!showsDetails && command.error ? (
        <div className="symbol-error" style={style}>
          <ErrorText error={command.error} />
        </div>
      ) : null}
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
    </>
  );
}
