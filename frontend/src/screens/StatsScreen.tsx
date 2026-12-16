import { useState } from "react";
import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import type { TopItem } from "../api/types";
import { HistoryModal } from "./HistoryModal";
import "./StatsScreen.css";

type Ranking = "album" | "track" | "artist";

const RANKING_LABELS: Record<Ranking, string> = {
  album: "Álbuns mais tocados",
  track: "Faixas mais tocadas",
  artist: "Artistas mais tocados",
};

/** Identificador de cada linha do ranking — o id DO TIPO do ranking. (Antes
 * era "release_id ?? track_id ?? artist_id": no ranking de faixas todas as
 * faixas do mesmo disco ficavam com o mesmo id do álbum, e o React, ao
 * trocar de aba, misturava linhas da aba anterior com as da nova.) */
function rankingKey(ranking: Ranking, item: TopItem): string {
  const id = ranking === "album" ? item.release_id : ranking === "track" ? item.track_id : item.artist_id;
  return `${ranking}-${id}`;
}

function rankingSubtitle(ranking: Ranking, item: TopItem): string | undefined {
  if (ranking === "album") return item.artist_names;
  if (ranking === "track") return [item.artist_names, item.release_title].filter(Boolean).join(" · ");
  return undefined;
}

function fmtDuration(h: number, m: number): string {
  return `${h}h${String(m).padStart(2, "0")}`;
}

export function StatsScreen() {
  const { refreshKey } = useRefresh();
  const [ranking, setRanking] = useState<Ranking>("album");
  const [historyOpen, setHistoryOpen] = useState(false);
  const { data: topbar } = useFetch(() => api.topbar(), [refreshKey]);
  const { data: fetched, loading } = useFetch(() => api.top(ranking, 15), [ranking, refreshKey]);
  // enquanto a aba nova carrega, não mostra a lista da aba anterior
  const top = fetched && fetched.by === ranking ? fetched : null;

  return (
    <div className="screen">
      <div className="stats-header">
        <h3 className="section-title">Resumo</h3>
        <button className="stats-history-btn" onClick={() => setHistoryOpen(true)}>
          🕓 Histórico
        </button>
      </div>
      {/* Duas linhas de três: horas (agulha · laser · total) e faixas
          (vinil · CD · total) — cada coluna é uma mídia, a última é o total */}
      <div className="stats-summary-caption">Horas ouvidas</div>
      <div className="stats-summary stats-summary-3">
        <div className="stats-summary-card">
          <div className="stats-summary-value">{topbar ? fmtDuration(topbar.needle.hours, topbar.needle.minutes) : "—"}</div>
          <div className="stats-summary-label">🪡 agulha</div>
        </div>
        <div className="stats-summary-card">
          <div className="stats-summary-value">{topbar ? fmtDuration(topbar.laser.hours, topbar.laser.minutes) : "—"}</div>
          <div className="stats-summary-label">💿 laser</div>
        </div>
        <div className="stats-summary-card">
          <div className="stats-summary-value">{topbar ? fmtDuration(topbar.total.hours, topbar.total.minutes) : "—"}</div>
          <div className="stats-summary-label">⏱ total</div>
        </div>
      </div>
      <div className="stats-summary-caption">Faixas ouvidas</div>
      <div className="stats-summary stats-summary-3">
        <div className="stats-summary-card">
          <div className="stats-summary-value">{topbar?.vinyl_tracks_played ?? "—"}</div>
          <div className="stats-summary-label">♪ vinil</div>
        </div>
        <div className="stats-summary-card">
          <div className="stats-summary-value">{topbar?.cd_tracks_played ?? "—"}</div>
          <div className="stats-summary-label">♪ CD</div>
        </div>
        <div className="stats-summary-card">
          <div className="stats-summary-value">{topbar?.total_tracks_played ?? "—"}</div>
          <div className="stats-summary-label">♪ total</div>
        </div>
      </div>

      <h3 className="section-title">Ranking</h3>
      <div className="stats-tabs">
        {(Object.keys(RANKING_LABELS) as Ranking[]).map((r) => (
          <button key={r} className={`stats-tab${ranking === r ? " is-active" : ""}`} onClick={() => setRanking(r)}>
            {r === "album" ? "Álbuns" : r === "track" ? "Faixas" : "Artistas"}
          </button>
        ))}
      </div>

      {(loading || !top) && <p className="loading-state">Carregando...</p>}
      {top && top.items.length === 0 && <p className="empty-state">Ainda não há execuções registradas.</p>}
      {top && top.items.length > 0 && (
        <ol className="stats-ranking">
          {top.items.map((item, i) => (
            <li key={rankingKey(ranking, item)} className="stats-ranking-row">
              <span className="stats-ranking-position">{i + 1}</span>
              <div className="stats-ranking-text">
                <div className="stats-ranking-title">{ranking === "artist" ? item.artist_name : item.title}</div>
                {rankingSubtitle(ranking, item) && (
                  <div className="stats-ranking-subtitle">{rankingSubtitle(ranking, item)}</div>
                )}
              </div>
              <span className="stats-ranking-count">▶ {item.play_count}</span>
            </li>
          ))}
        </ol>
      )}

      {historyOpen && <HistoryModal onClose={() => setHistoryOpen(false)} />}
    </div>
  );
}
