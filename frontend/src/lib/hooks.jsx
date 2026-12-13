import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { AnchoringOverlay, useToast } from "../components/ui.jsx";

/** Load data; returns { data, error, loading, reload }. Keeps old data while reloading. */
export function useLoad(loader, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const seq = useRef(0);
  const run = useCallback(async () => {
    const id = ++seq.current;
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await loader();
      if (id === seq.current) setState({ data, error: null, loading: false });
    } catch (error) {
      if (id === seq.current) setState({ data: null, error, loading: false });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { run(); }, [run]);
  return { ...state, reload: run };
}

// Every write signs a record and waits for the Registry to anchor it, which takes a few
// seconds. run() shows the progress overlay, then a toast, and returns the result (or null).
const ActionCtx = createContext(null);

export function ActionProvider({ children }) {
  const toast = useToast();
  const [busy, setBusy] = useState(null);
  const run = useCallback(async (label, fn, success) => {
    setBusy(label);
    try {
      const result = await fn();
      if (success) toast.success(typeof success === "function" ? success(result) : success);
      return result;
    } catch (exc) {
      toast.error("Not done", exc.message);
      return null;
    } finally {
      setBusy(null);
    }
  }, [toast]);
  return (
    <ActionCtx.Provider value={run}>
      {children}
      <AnchoringOverlay open={!!busy} label={busy} />
    </ActionCtx.Provider>
  );
}
export const useAction = () => useContext(ActionCtx);
