import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useRefresh } from "../hooks/useRefresh";
import type { RefreshCollectionStatus } from "../api/types";
import "./CollectionRefreshButton.css";

const POLL_MS = 2000;

/** Botão "Atualizar coleção do Discogs" — dispara a rotina de baixar e
 * substituir toda a base (backend/importer/import_collection.py --refresh)
 * pelo app, em vez de precisar abrir o terminal.
 *
 * Só aparece no desktop (ver CollectionRefreshButton.css — escondido por
 * padrão, mostrado a partir de 768px de largura de tela: no celular essa
 * ação não faz sentido, é coisa de quem está mexendo na coleção). Também só
 * renderiza alguma coisa quando a API confirma que a rotina está disponível
 * neste ambiente (rodando localmente, com DISCOGS_TOKEN configurado) — se o
 * app estiver sendo visto em produção, o componente simplesmente não mostra
 * nada, em vez de mostrar um botão que ia sempre falhar (ver
 * backend/app/routers/admin.py pra trava do lado do servidor). */
export function CollectionRefreshButton() {
  const { bump } = useRefresh();
  const [status, setStatus] = useState<RefreshCollectionStatus | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  async function loadStatus() {
    try {
      const s = await api.refreshCollectionStatus();
      setStatus(s);
      return s;
    } catch {
      setStatus(null);
      return null;
    }
  }

  useEffect(() => {
    loadStatus();
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, []);

  useEffect(() => {
    if (status?.status === "running") {
      pollRef.current = window.setInterval(async () => {
        const s = await loadStatus();
        if (s && s.status !== "running" && pollRef.current) {
          window.clearInterval(pollRef.current);
          pollRef.current = null;
          bump(); // recarrega topbar/telas — a coleção pode ter mudado
        }
      }, POLL_MS);
      return () => {
        if (pollRef.current) window.clearInterval(pollRef.current);
      };
    }
  }, [status?.status, bump]);

  async function handleConfirm() {
    setConfirming(false);
    setStartError(null);
    try {
      await api.refreshCollection();
      await loadStatus();
    } catch (err) {
      setStartError(err instanceof Error ? err.message : String(err));
    }
  }

  if (!status || !status.available) return null;

  const running = status.status === "running";

  return (
    <div className="collection-refresh">
      <h3 className="section-title">Administração</h3>
      <p className="collection-refresh-hint">
        Baixa a coleção inteira do Discogs de novo e sobrepõe os dados cadastrais (álbuns, faixas, créditos) — o
        histórico de audição nunca é apagado.
      </p>

      {!running && !confirming && (
        <button className="collection-refresh-btn" onClick={() => setConfirming(true)}>
          ⟳ Atualizar coleção do Discogs
        </button>
      )}

      {!running && confirming && (
        <div className="collection-refresh-confirm">
          <span>Confirma? Isso pode levar alguns minutos.</span>
          <button className="collection-refresh-btn" onClick={handleConfirm}>
            Confirmar
          </button>
          <button className="collection-refresh-btn collection-refresh-btn-secondary" onClick={() => setConfirming(false)}>
            Cancelar
          </button>
        </div>
      )}

      {running && (
        <p className="collection-refresh-progress">
          Atualizando...{" "}
          {status.progress ? `${status.progress.current}/${status.progress.total}` : "iniciando"}
        </p>
      )}

      {status.status === "done" && status.result && !running && (
        <p className="collection-refresh-result">
          ✓ Última atualização: {status.result.imported} álbuns gravados, {status.result.copies} cópias.
        </p>
      )}

      {status.status === "error" && status.error && !running && (
        <p className="collection-refresh-error">Erro na última atualização: {status.error}</p>
      )}

      {startError && <p className="collection-refresh-error">Não foi possível iniciar: {startError}</p>}
    </div>
  );
}
