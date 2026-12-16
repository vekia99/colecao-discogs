import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import { CollectionRefreshButton } from "../components/CollectionRefreshButton";
import { WearPartCard } from "../components/WearPartCard";
import { LASER_CONFIG, NEEDLE_CONFIG } from "../components/wearParts";

function fmtDuration(h: number, m: number): string {
  return `${h}h${String(m).padStart(2, "0")}`;
}

/** Tamanho da coleção cadastrada: total de álbuns, total de títulos/faixas e
 * a soma da duração de todas as faixas — sem relação com histórico de
 * audição (isso fica na aba Estatísticas). */
export function CollectionScreen() {
  const { refreshKey } = useRefresh();
  const { data: collection } = useFetch(() => api.collectionSummary(), [refreshKey]);

  return (
    <div className="screen">
      <h3 className="section-title">Coleção</h3>
      <div className="stats-summary">
        <div className="stats-summary-card">
          <div className="stats-summary-value">{collection?.total_albums ?? "—"}</div>
          <div className="stats-summary-label">💿 total de álbuns</div>
        </div>
        <div className="stats-summary-card">
          <div className="stats-summary-value">{collection?.total_titles ?? "—"}</div>
          <div className="stats-summary-label">🎵 total de títulos</div>
        </div>
        <div className="stats-summary-card">
          <div className="stats-summary-value">
            {collection ? fmtDuration(collection.total_duration.hours, collection.total_duration.minutes) : "—"}
          </div>
          <div className="stats-summary-label">⏳ horas das faixas</div>
        </div>
      </div>

      <WearPartCard config={NEEDLE_CONFIG} />
      <WearPartCard config={LASER_CONFIG} />

      <CollectionRefreshButton />
    </div>
  );
}
