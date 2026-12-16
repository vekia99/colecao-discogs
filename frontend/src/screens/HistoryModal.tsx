import { useState } from "react";
import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import { Modal } from "../components/Modal";
import { MediaBadge } from "../components/MediaBadge";
import "./HistoryModal.css";

function formatPlayedAt(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Histórico das últimas execuções registradas, com botão para desfazer uma
 * marcação errada. É assim que se "edita" o histórico: como cada execução é
 * um evento imutável (ver CLAUDE.md), corrigir um lançamento errado é
 * desfazer o evento errado e, se for o caso, registrar de novo na faixa certa
 * (pela busca ou pelo álbum). */
export function HistoryModal({ onClose }: { onClose: () => void }) {
  const { bump } = useRefresh();
  const [nonce, setNonce] = useState(0);
  const { data, loading, error } = useFetch(() => api.recentPlays(50), [nonce]);
  const [pendingId, setPendingId] = useState<number | null>(null);

  async function handleUndo(playId: number) {
    setPendingId(playId);
    try {
      await api.undoPlay(playId);
      bump();
      setNonce((n) => n + 1);
    } finally {
      setPendingId(null);
    }
  }

  return (
    <Modal title="Histórico de execuções" onClose={onClose}>
      {loading && <p className="loading-state">Carregando...</p>}
      {error && <p className="error-state">Erro ao carregar histórico: {error}</p>}
      {data && data.items.length === 0 && <p className="empty-state">Nenhuma execução registrada ainda.</p>}
      {data && data.items.length > 0 && (
        <ul className="history-list">
          {data.items.map((p) => (
            <li key={p.play_id} className="history-row">
              <div className="history-row-info">
                <div className="history-row-title">
                  {p.position ? `${p.position} — ` : ""}
                  {p.track_title}
                </div>
                <div className="history-row-subtitle">
                  {p.artist_names ?? "?"} — {p.release_title}
                </div>
                <div className="history-row-meta">
                  <MediaBadge media={p.media_type} />
                  <span>{formatPlayedAt(p.played_at)}</span>
                </div>
              </div>
              <button
                className="history-row-undo"
                onClick={() => handleUndo(p.play_id)}
                disabled={pendingId === p.play_id}
              >
                {pendingId === p.play_id ? "…" : "Desfazer"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
