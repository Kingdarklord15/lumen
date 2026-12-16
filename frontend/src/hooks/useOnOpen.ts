import { useEffect, useRef } from "react";

/** Runs `fn` once when the page opens. During development React runs effects twice on purpose
 *  (StrictMode); for slow work such as checking a claim, that would do everything twice. */
export function useOnOpen(fn: () => void) {
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    fn();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
