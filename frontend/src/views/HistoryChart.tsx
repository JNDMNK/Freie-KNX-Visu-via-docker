import { type PointerEvent, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type Curve, type Device, type Span } from '../api';
import {
  type Known,
  momentText,
  periodText,
  pieces,
  scale,
  shiftDay,
  summaryText,
  valueText,
} from '../curve';
import { ErrorText } from '../errors';
import { formatDay, formatNumber } from '../i18n';
import { useTask } from '../task';

const SPANS = ['day', 'week', 'year'] as const;
const HEIGHT = 220;
const EDGE = { top: 10, right: 10, bottom: 24, left: 46 };

/** What a device measured during a day, a week or a year. */
export function History({ device }: { device: Device }) {
  const { t } = useTranslation();
  const [span, setSpan] = useState<Span>('day');
  const [day, setDay] = useState<string | null>(null);
  const [shown, setShown] = useState<{ curve: Curve; span: Span } | null>(null);
  const { busy, error, run } = useTask();
  useEffect(() => {
    let current = true;
    void run(async () => {
      const curve = await api.history(device.id, span, day);
      if (current) setShown({ curve, span });
    });
    return () => {
      current = false;
    };
  }, [run, device.id, span, day]);

  const curve = shown?.curve;
  const step = (by: 1 | -1, name: string, sign: string, possible: boolean) => (
    <button
      type="button"
      className="quiet period-step"
      aria-label={t(name)}
      disabled={!possible || busy}
      onClick={() => curve && setDay(shiftDay(curve.day, span, by))}
    >
      {sign}
    </button>
  );
  return (
    <section className="history" aria-label={t('history.title')} aria-busy={busy}>
      <div className="segments">
        {SPANS.map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={span === name}
            onClick={() => setSpan(name)}
          >
            {t(`history.${name}`)}
          </button>
        ))}
      </div>
      {shown && curve && (
        <>
          <div className="period">
            {step(-1, 'history.back', '‹', curve.since !== null && curve.since < curve.start)}
            <strong>{periodText(curve, shown.span)}</strong>
            {step(1, 'history.forward', '›', Date.parse(curve.end) <= Date.now())}
          </div>
          {curve.since === null ? (
            <p className="hint">{t('history.none')}</p>
          ) : (
            <Diagram key={`${curve.start}${shown.span}`} curve={curve} span={shown.span} />
          )}
        </>
      )}
      <ErrorText error={error} />
    </section>
  );
}

function Diagram({ curve, span }: { curve: Curve; span: Span }) {
  const { t } = useTranslation();
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [chosen, setChosen] = useState<number | null>(null);
  useEffect(() => {
    if (!frame.current) return;
    const observer = new ResizeObserver(([entry]) => entry && setWidth(entry.contentRect.width));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  const { moments, counted } = curve;
  const known = moments.filter((moment): moment is Known => moment.value !== null);
  if (known.length === 0) return <p className="hint">{summaryText(curve)}</p>;

  const lows = known.map((moment) => moment.low ?? moment.value);
  const highs = known.map((moment) => moment.high ?? moment.value);
  const ticks = scale(counted ? 0 : Math.min(...lows), Math.max(...highs));
  const [bottom, top] = [ticks[0] ?? 0, ticks.at(-1) ?? 1];
  const [start, end] = [Date.parse(curve.start), Date.parse(curve.end)];
  const inside = {
    width: Math.max(0, width - EDGE.left - EDGE.right),
    height: HEIGHT - EDGE.top - EDGE.bottom,
  };
  const band = inside.width / moments.length;
  const y = (value: number) =>
    EDGE.top + inside.height * (1 - (value - bottom) / (top - bottom || 1));
  /** A line goes by time, bars stand side by side. */
  const x = (at: string) => {
    if (counted) return EDGE.left + band * (moments.findIndex((item) => item.at === at) + 0.5);
    const middle = Date.parse(at) + curve.step * 30_000;
    return EDGE.left + (inside.width * (middle - start)) / (end - start);
  };
  const active = chosen === null ? undefined : known[chosen];

  function point(event: PointerEvent<HTMLInputElement>) {
    const at = event.clientX - event.currentTarget.getBoundingClientRect().left + EDGE.left;
    let nearest = 0;
    known.forEach((moment, index) => {
      if (Math.abs(x(moment.at) - at) < Math.abs(x(known[nearest]?.at ?? '') - at)) nearest = index;
    });
    setChosen(nearest);
  }

  const describe = (moment: Known) => {
    const text = valueText(curve, moment.value);
    if (counted || moment.low === null || moment.high === null || moment.low === moment.high)
      return text;
    return t('history.between', {
      value: text,
      low: valueText(curve, moment.low),
      high: valueText(curve, moment.high),
    });
  };

  return (
    <>
      <p className="readout">
        {active ? (
          <>
            {momentText(curve, span, active.at)}: <strong>{describe(active)}</strong>
          </>
        ) : (
          summaryText(curve)
        )}
      </p>
      <div className="diagram" ref={frame}>
        {width > 0 && (
          <svg width={width} height={HEIGHT} aria-hidden="true">
            {ticks.map((tick) => (
              <g key={tick}>
                <line x1={EDGE.left} x2={width - EDGE.right} y1={y(tick)} y2={y(tick)} />
                <text x={EDGE.left - 6} y={y(tick)} dy="0.35em" textAnchor="end">
                  {formatNumber(tick, 2)}
                </text>
              </g>
            ))}
            {labels(curve, span).map(({ at, share, text }) => (
              <text
                key={at}
                x={EDGE.left + inside.width * share}
                y={HEIGHT - 6}
                textAnchor="middle"
              >
                {text}
              </text>
            ))}
            {counted
              ? known.map((moment) => (
                  <path
                    key={moment.at}
                    className={active && active !== moment ? 'bar rest' : 'bar'}
                    d={bar(x(moment.at), y(moment.value), y(0), Math.min(24, band - 2))}
                  />
                ))
              : pieces(moments, curve.step).map((piece) => (
                  <g key={piece[0]?.at}>
                    {span !== 'day' && (
                      <polygon
                        points={[
                          ...piece.map((m) => `${x(m.at)},${y(m.high ?? m.value)}`),
                          ...piece.map((m) => `${x(m.at)},${y(m.low ?? m.value)}`).reverse(),
                        ].join(' ')}
                      />
                    )}
                    {piece.length > 1 ? (
                      <polyline points={piece.map((m) => `${x(m.at)},${y(m.value)}`).join(' ')} />
                    ) : (
                      piece.map((m) => <circle key={m.at} cx={x(m.at)} cy={y(m.value)} r="2" />)
                    )}
                  </g>
                ))}
            {active && !counted && (
              <>
                <line
                  className="cross"
                  x1={x(active.at)}
                  x2={x(active.at)}
                  y1={EDGE.top}
                  y2={HEIGHT - EDGE.bottom}
                />
                <circle className="spot" cx={x(active.at)} cy={y(active.value)} r="5" />
              </>
            )}
          </svg>
        )}
        {/* Invisible above the diagram: finger, mouse and arrow keys choose a moment. */}
        <input
          type="range"
          className="diagram-input"
          aria-label={t('history.choose')}
          aria-valuetext={
            active ? `${momentText(curve, span, active.at)}: ${describe(active)}` : ''
          }
          style={{ left: EDGE.left, width: inside.width }}
          min={0}
          max={known.length - 1}
          value={chosen ?? known.length - 1}
          onChange={(event) => setChosen(Number(event.target.value))}
          onPointerDown={point}
          onPointerMove={point}
          onPointerLeave={() => setChosen(null)}
          onBlur={() => setChosen(null)}
        />
      </div>
      {!counted && span !== 'day' && <p className="hint">{t('history.legend')}</p>}
      <details>
        <summary>{t('history.table')}</summary>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>{t('history.time')}</th>
                <th>{t(counted ? 'history.used' : 'history.average')}</th>
                {!counted && <th>{t('history.low')}</th>}
                {!counted && <th>{t('history.high')}</th>}
              </tr>
            </thead>
            <tbody>
              {known.map((moment) => (
                <tr key={moment.at}>
                  <td>{momentText(curve, span, moment.at)}</td>
                  <td>{valueText(curve, moment.value)}</td>
                  {!counted && <td>{valueText(curve, moment.low ?? moment.value)}</td>}
                  {!counted && <td>{valueText(curve, moment.high ?? moment.value)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

/** A column with a rounded top. */
function bar(middle: number, top: number, base: number, width: number): string {
  const half = Math.max(1, width) / 2;
  const round = Math.min(4, half, Math.max(0, base - top));
  return (
    `M${middle - half},${base}V${top + round}q0,${-round} ${round},${-round}` +
    `H${middle + half - round}q${round},0 ${round},${round}V${base}Z`
  );
}

/** Below the diagram: hours, weekdays or months. `share` is the place from left to right. */
function labels(curve: Curve, span: Span): { at: string; share: number; text: string }[] {
  const [start, length] = [
    Date.parse(curve.start),
    Date.parse(curve.end) - Date.parse(curve.start),
  ];
  const [count, options]: [number, Intl.DateTimeFormatOptions] = {
    day: [4, { hour: '2-digit', minute: '2-digit' }] as const,
    week: [7, { weekday: 'short' }] as const,
    year: [12, { month: 'narrow' }] as const,
  }[span] as [number, Intl.DateTimeFormatOptions];
  return Array.from({ length: count }, (_, n) => {
    const share = span === 'day' ? n / count : (n + 0.5) / count;
    const at = new Date(start + length * share).toISOString();
    return { at, share, text: formatDay(at, options) };
  });
}
