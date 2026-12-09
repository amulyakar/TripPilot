import { useEffect, useState } from 'react';

/**
 * The current time in milliseconds, re-read every second while `active`.
 * One shared tick for the whole page keeps every elapsed clock in step.
 */
export function useNow(active: boolean, intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const handle = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(handle);
  }, [active, intervalMs]);

  return now;
}
