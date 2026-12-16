import { useEffect, useState, type DependencyList } from "react";

interface FetchState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

interface Result<T> {
  deps: DependencyList; // deps da busca que gerou este resultado
  data: T | null;
  error: string | null;
}

function sameDeps(a: DependencyList, b: DependencyList): boolean {
  return a.length === b.length && a.every((v, i) => Object.is(v, b[i]));
}

/** Roda `fn` sempre que `deps` mudar e devolve data/loading/error. Descarta o
 * resultado se um novo fetch começar antes do anterior terminar (evita
 * "race condition" ao digitar rápido numa busca, por exemplo).
 *
 * O estado só é gravado quando a busca termina; `loading` é calculado na
 * renderização (o último resultado é de deps diferentes das atuais). Enquanto
 * carrega, `data` continua com o resultado anterior. */
export function useFetch<T>(fn: () => Promise<T>, deps: DependencyList): FetchState<T> {
  const [result, setResult] = useState<Result<T> | null>(null);

  useEffect(() => {
    let cancelled = false;
    fn()
      .then((data) => {
        if (!cancelled) setResult({ deps, data, error: null });
      })
      .catch((err: unknown) => {
        if (!cancelled) setResult({ deps, data: null, error: err instanceof Error ? err.message : String(err) });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  const loading = result === null || !sameDeps(result.deps, deps);
  return { data: result?.data ?? null, loading, error: loading ? null : (result?.error ?? null) };
}
