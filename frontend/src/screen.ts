import { useSyncExternalStore } from 'react';
import { type Home, SCREENS, type Screen } from './api';
import { scenesOf } from './home';

const PHONE_WIDTH = 640;
const PHONE_SIDE = 500; // the shorter side, so a phone stays a phone when it is turned
const TABLET_WIDTH = 1200;

export function screenFor(width: number, height: number, isTouch: boolean): Screen {
  if (width <= PHONE_WIDTH || (isTouch && Math.min(width, height) <= PHONE_SIDE)) return 'phone';
  return isTouch || width <= TABLET_WIDTH ? 'tablet' : 'pc';
}

const address = new URLSearchParams(window.location.search);
/** The preview shows a class of its own choice. */
const chosen = SCREENS.find((name) => name === address.get('klasse'));

function current(): Screen {
  const isTouch = window.matchMedia?.('(pointer: coarse)').matches ?? false;
  return chosen ?? screenFor(window.innerWidth, window.innerHeight, isTouch);
}

function subscribe(listener: () => void) {
  window.addEventListener('resize', listener);
  return () => window.removeEventListener('resize', listener);
}

export const useScreen = (): Screen => useSyncExternalStore(subscribe, current);

/** The view asked for in the address, by the preview. */
export const previewView = Number(address.get('ansicht')) || null;

/** What a view leaves out disappears here, so no page has to think of it. */
export function allowed(home: Home): Home {
  if (home.settings.mode === 'rooms') return { ...home, plans: [] };
  if (home.settings.mode === 'map') return { ...home, spaces: [] };
  return home;
}

/** Whether this address shows something in the view. */
function exists(home: Home, page: string): boolean {
  const [name, id] = page.split('/');
  if (name === 'karte') {
    return id ? home.plans.some((plan) => String(plan.id) === id) : home.plans.length > 0;
  }
  if (name === 'szenen') return scenesOf(home).length > 0;
  if (home.settings.mode === 'map') return false;
  return !id || home.spaces.some((space) => String(space.id) === id);
}

/**
 * The page the app opens with. A start page for this class of devices comes first, then what
 * the user chose last, then what the admin set for the view.
 */
export function startPage(home: Home, screen: Screen, last: string | null): string {
  const own = home.settings[screen].start;
  const pages = [own, home.settings.mode === 'both' ? last : null, home.settings.start];
  return (
    pages.find((page) => page && exists(home, page)) ??
    (home.settings.mode === 'map' ? 'karte' : 'raeume')
  );
}
