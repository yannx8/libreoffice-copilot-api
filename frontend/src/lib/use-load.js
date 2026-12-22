import {useCallback, useEffect, useRef, useState} from 'react';

/** Load data on mount and whenever `key` changes. Old data stays visible while it reloads. */
export function useLoad(key, load) {
  const [state, setState] = useState({data: null, error: null});
  const latest = useRef(0);
  const loader = useRef(load);
  loader.current = load;
  const reload = useCallback(async () => {
    const call = ++latest.current;
    try {
      const data = await loader.current();
      if (call === latest.current) setState({data, error: null});
    } catch (error) {
      if (call === latest.current) setState((old) => ({...old, error}));
    }
  }, []);
  useEffect(() => {
    reload();
    return () => { latest.current++; };
  }, [key, reload]);
  return {...state, reload};
}

/** Run one action at a time and keep its error. */
export function useAction() {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const run = async (name, action) => {
    setBusy(name);
    setError(null);
    try {
      return await action();
    } catch (problem) {
      setError(problem);
      return undefined;
    } finally {
      setBusy(null);
    }
  };
  return {busy, error, run};
}
