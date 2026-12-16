import { createContext, useContext, useState, useCallback } from "react";

// Barramento minúsculo: qualquer tela que registra/desfaz uma execução chama
// bump(), e quem depende de estatísticas agregadas (TopBar, StatsScreen)
// escuta `refreshKey` num useEffect pra buscar os dados de novo. Evita ter
// que "levantar estado" manualmente por toda a árvore de componentes.

interface RefreshContextValue {
  refreshKey: number;
  bump: () => void;
}

export const RefreshContext = createContext<RefreshContextValue>({
  refreshKey: 0,
  bump: () => {},
});

export function useRefreshProvider(): RefreshContextValue {
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = useCallback(() => setRefreshKey((k) => k + 1), []);
  return { refreshKey, bump };
}

export function useRefresh(): RefreshContextValue {
  return useContext(RefreshContext);
}
