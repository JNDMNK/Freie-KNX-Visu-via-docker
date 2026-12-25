import { useCallback, useEffect, useState } from 'react';
import { recall, remember } from './storage';

const IDLE_MS = 2 * 60_000;

/**
 * For tablets on a wall: full screen, the display stays on, and after a while without a touch
 * the app goes back to its start page.
 */
export function useKiosk(onIdle: () => void) {
  const [active, setActive] = useState(() => recall('kiosk') === 'on');

  const setKiosk = useCallback((on: boolean) => {
    remember('kiosk', on ? 'on' : null);
    setActive(on);
    // Not every browser can, and an installed app may be on full screen already.
    if (on) void document.documentElement.requestFullscreen?.().catch(() => {});
    else if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
  }, []);

  useEffect(() => {
    if (!active) return;
    let lock: WakeLockSentinel | undefined;
    let ended = false;
    let timer: ReturnType<typeof setTimeout>;
    // The browser releases the lock whenever the page is hidden.
    async function stayOn() {
      if (document.visibilityState !== 'visible') return;
      try {
        lock = await navigator.wakeLock?.request('screen');
        if (ended) await lock?.release();
      } catch {
        // For example when the battery is low.
      }
    }
    function touched() {
      clearTimeout(timer);
      timer = setTimeout(onIdle, IDLE_MS);
    }
    void stayOn();
    touched();
    document.addEventListener('visibilitychange', stayOn);
    window.addEventListener('pointerdown', touched);
    window.addEventListener('keydown', touched);
    return () => {
      ended = true;
      clearTimeout(timer);
      void lock?.release();
      document.removeEventListener('visibilitychange', stayOn);
      window.removeEventListener('pointerdown', touched);
      window.removeEventListener('keydown', touched);
    };
  }, [active, onIdle]);

  return [active, setKiosk] as const;
}
