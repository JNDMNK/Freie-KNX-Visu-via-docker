import { useSyncExternalStore } from 'react';

/** Chromium only: lets the app ask for its installation. */
interface InstallPrompt extends Event {
  prompt: () => Promise<unknown>;
}

let offer: InstallPrompt | null = null;
const listeners = new Set<() => void>();

function setOffer(event: InstallPrompt | null) {
  offer = event;
  for (const listener of listeners) listener();
}

window.addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault();
  setOffer(event as InstallPrompt);
});
window.addEventListener('appinstalled', () => setOffer(null));

export function registerWorker() {
  // Browsers allow it only over HTTPS. Without it everything but the offline notice works.
  if (import.meta.env.PROD && window.isSecureContext && 'serviceWorker' in navigator) {
    void navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** `installed`, `offered` with a button, `insecure` without HTTPS, or `manual` by the browser menu. */
export function useInstall() {
  const prompt = useSyncExternalStore(subscribe, () => offer);
  const installed = window.matchMedia?.('(display-mode: standalone)').matches ?? false;
  const state = installed
    ? 'installed'
    : prompt
      ? 'offered'
      : window.isSecureContext
        ? 'manual'
        : 'insecure';
  async function install() {
    if (!prompt) return;
    setOffer(null); // it works only once
    await prompt.prompt();
  }
  return { state, install } as const;
}
