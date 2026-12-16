import { useEffect, useState, type DependencyList } from "react";

interface FetchState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

/** Roda `fn` sempre que `deps` mudar e guarda data/loading/error. Descarta o
 * resultado se um novo fetch começar antes do anterior terminar (evita
 * "race condition" ao digitar rápido numa busca, por exemplo). */
export function useFetch<T>(fn: () => Promise<T>, deps: DependencyList): FetchState<T> {
  const [state, setState] = useState<FetchState<T>>({ data: null, loading: true, error: null });

  useEffect(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    fn()
      .then((data) => {
        if (!cancelled) setState({ data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (!cancelled) setState({ data: null, loading: false, error: err instanceof Error ? err.message : String(err) });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return state;
}
