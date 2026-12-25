import { useEffect, useState } from 'react';
import type { Device } from './api';
import { answerSlot, point } from './home';
import { useLive, type Value } from './live';

const ANSWER_MS = 5000;
const SENT_MS = 3000;

interface Command {
  slot: string;
  value: Value;
}

/**
 * Sends commands of one device and follows them until the bus reports back.
 * `pending` marks a command without an answer yet, `silent` one that got none.
 * `sent` appears for a moment where nothing can answer.
 */
export function useCommand(device: Device) {
  const { points, write } = useLive();
  const [phase, setPhase] = useState<'idle' | 'pending' | 'silent' | 'sent'>('idle');
  const [waitsFor, setWaitsFor] = useState<{ slot: string; before: string | null } | null>(null);
  const [asking, setAsking] = useState<Command | null>(null);
  const [error, setError] = useState<unknown>(null);

  const reported = waitsFor && (point(device, waitsFor.slot, points)?.reported_at ?? null);
  useEffect(() => {
    if (!waitsFor) return;
    if (reported !== waitsFor.before) {
      setWaitsFor(null);
      setPhase('idle');
      return;
    }
    const timer = setTimeout(() => {
      setPhase('silent');
    }, ANSWER_MS);
    return () => clearTimeout(timer);
  }, [waitsFor, reported]);

  useEffect(() => {
    if (phase !== 'sent') return;
    const timer = setTimeout(() => setPhase('idle'), SENT_MS);
    return () => clearTimeout(timer);
  }, [phase]);

  async function execute({ slot, value }: Command) {
    const id = device.slots[slot];
    if (id === undefined) return;
    const answer = answerSlot(device, slot);
    setAsking(null);
    setError(null);
    setPhase('pending');
    setWaitsFor(
      answer ? { slot: answer, before: point(device, answer, points)?.reported_at ?? null } : null,
    );
    try {
      await write(id, value);
      if (!answer) setPhase('sent');
    } catch (caught) {
      setWaitsFor(null);
      setPhase('idle');
      setError(caught);
    }
  }

  return {
    phase,
    error,
    asking,
    send: (slot: string, value: Value) => {
      if (device.confirm) setAsking({ slot, value });
      else void execute({ slot, value });
    },
    confirm: () => asking && void execute(asking),
    cancel: () => setAsking(null),
  };
}
