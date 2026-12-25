import {
  type PointerEvent,
  type ReactNode,
  type Ref,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';
import type { Plan } from '../api';
import { fitScale, keepInside, type Size, type View, zoomAt } from '../plans';

const DRAG_PX = 6;

export interface StageHandle {
  /** The place on the plan under a point of the screen, or null beside it. */
  toPlan: (clientX: number, clientY: number) => { x: number; y: number } | null;
  /** The middle of what is visible. */
  middle: () => { x: number; y: number };
}

interface Props {
  plan: Pick<Plan, 'name' | 'image' | 'width' | 'height'>;
  ref?: Ref<StageHandle>;
  /** Gets the width of the plan on the screen, as symbols grow with it. */
  children: (planWidth: number) => ReactNode;
  overlay?: ReactNode;
  /** For the editor: a pointer that goes down beside every symbol. True takes it over. */
  onBackground?: (event: PointerEvent) => boolean;
}

/** Shows a plan and lets it be moved and zoomed by touch, mouse wheel and buttons. */
export function PlanStage({ plan, ref, children, overlay, onBackground }: Props) {
  const { t } = useTranslation();
  const element = useRef<HTMLDivElement>(null);
  const [area, setArea] = useState<Size | null>(null);
  const [chosen, setChosen] = useState<View | null>(null); // null: the whole plan
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const dragged = useRef(false);
  const start = useRef({ x: 0, y: 0 });

  const view =
    area && keepInside(chosen ?? { scale: fitScale(plan, area), x: 0, y: 0 }, plan, area);
  const latest = useRef({ view, area });
  latest.current = { view, area };

  // biome-ignore lint/correctness/useExhaustiveDependencies: another plan starts as a whole
  useEffect(() => setChosen(null), [plan.image]);

  const zoom = useCallback(
    (factor: number, at?: { x: number; y: number }) => {
      const { view: now, area: room } = latest.current;
      if (!now || !room) return;
      setChosen(zoomAt(now, factor, at ?? { x: room.width / 2, y: room.height / 2 }, plan, room));
    },
    [plan],
  );

  useEffect(() => {
    const stage = element.current;
    if (!stage) return;
    const measure = () => {
      if (stage.clientWidth > 0 && stage.clientHeight > 0)
        setArea({ width: stage.clientWidth, height: stage.clientHeight });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(stage);
    // React listens passively, but the page must not scroll while zooming.
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      const box = stage.getBoundingClientRect();
      const lines = event.deltaMode === 1 ? 30 : 1;
      zoom(Math.exp((-event.deltaY * lines) / 400), {
        x: event.clientX - box.left,
        y: event.clientY - box.top,
      });
    };
    stage.addEventListener('wheel', wheel, { passive: false });
    return () => {
      observer.disconnect();
      stage.removeEventListener('wheel', wheel);
    };
  }, [zoom]);

  useImperativeHandle(ref, () => {
    const toPlan = (clientX: number, clientY: number) => {
      const box = element.current?.getBoundingClientRect();
      const now = latest.current.view;
      if (!box || !now) return null;
      if (clientX < box.left || clientX > box.right || clientY < box.top || clientY > box.bottom)
        return null;
      const x = (clientX - box.left - now.x) / (plan.width * now.scale);
      const y = (clientY - box.top - now.y) / (plan.height * now.scale);
      return x < 0 || x > 1 || y < 0 || y > 1 ? null : { x, y };
    };
    return {
      toPlan,
      middle: () => {
        const box = element.current?.getBoundingClientRect();
        const center = box && toPlan(box.left + box.width / 2, box.top + box.height / 2);
        return center || { x: 0.5, y: 0.5 };
      },
    };
  }, [plan]);

  function down(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    if (pointers.current.size === 0) {
      dragged.current = false;
      if (onBackground?.(event)) return;
    }
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    start.current = { x: event.clientX, y: event.clientY };
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const before = pointers.current.get(event.pointerId);
    const now = { x: event.clientX, y: event.clientY };
    if (!before || !view || !area) return;
    const other = [...pointers.current].find(([id]) => id !== event.pointerId)?.[1];
    if (!dragged.current) {
      const distance = Math.hypot(now.x - start.current.x, now.y - start.current.y);
      if (!other && distance < DRAG_PX) return;
      dragged.current = true;
    }
    // From here on the finger moves the plan, not what lies under it.
    element.current?.setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, now);
    if (!other) {
      const moved = { ...view, x: view.x + now.x - before.x, y: view.y + now.y - before.y };
      setChosen(keepInside(moved, plan, area));
      return;
    }
    const box = element.current?.getBoundingClientRect();
    if (!box) return;
    const spread = (point: { x: number; y: number }) =>
      Math.max(1, Math.hypot(point.x - other.x, point.y - other.y));
    const middle = {
      x: (now.x + other.x) / 2 - box.left,
      y: (now.y + other.y) / 2 - box.top,
    };
    const shifted = {
      ...view,
      x: view.x + (now.x - before.x) / 2,
      y: view.y + (now.y - before.y) / 2,
    };
    setChosen(zoomAt(shifted, spread(now) / spread(before), middle, plan, area));
  }

  const up = (event: PointerEvent) => pointers.current.delete(event.pointerId);

  return (
    <div className="stage-frame">
      <div
        ref={element}
        className="stage"
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onClickCapture={(event) => {
          if (!dragged.current || event.detail === 0) return; // 0: by keyboard
          event.stopPropagation();
          event.preventDefault();
        }}
      >
        {view && (
          <div
            className="plan"
            style={{
              width: plan.width * view.scale,
              height: plan.height * view.scale,
              transform: `translate(${view.x}px, ${view.y}px)`,
            }}
          >
            <img src={plan.image} alt={plan.name} draggable={false} />
            {children(plan.width * view.scale)}
          </div>
        )}
        {overlay}
      </div>
      <div className="zoom">
        <button type="button" aria-label={t('map.zoomIn')} onClick={() => zoom(1.5)}>
          +
        </button>
        <button type="button" aria-label={t('map.zoomOut')} onClick={() => zoom(1 / 1.5)}>
          −
        </button>
        <button type="button" aria-label={t('map.whole')} onClick={() => setChosen(null)}>
          ⤢
        </button>
      </div>
    </div>
  );
}
