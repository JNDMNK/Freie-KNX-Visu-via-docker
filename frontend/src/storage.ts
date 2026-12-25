/** Small things this browser remembers. Storage can be switched off, then it forgets them. */
const isPreview = new URLSearchParams(window.location.search).has('vorschau');

type Key = 'view' | 'ansicht' | 'sidebar' | 'kiosk';

export function recall(key: Key): string | null {
  if (isPreview) return null; // the preview shows what somebody new would see
  try {
    return localStorage.getItem(`knxvisu.${key}`);
  } catch {
    return null;
  }
}

export function remember(key: Key, value: string | null) {
  if (isPreview) return;
  try {
    if (value === null) localStorage.removeItem(`knxvisu.${key}`);
    else localStorage.setItem(`knxvisu.${key}`, value);
  } catch {
    // Then it starts anew next time.
  }
}
