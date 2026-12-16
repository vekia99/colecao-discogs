import { useState } from "react";
import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import { Modal } from "../components/Modal";
import { MediaBadge } from "../components/MediaBadge";
import { TrackRow } from "../components/TrackRow";
import { TrackEditorModal } from "./TrackEditorModal";
import type { AlbumCopy, AlbumTrack } from "../api/types";
import "./AlbumDetailModal.css";

/** faixas de um crédito como o Discogs escreve ("2 to 6, 8 to 12") -> "2 a 6, 8 a 12" */
function tracksLabel(tracks: string): string {
  return tracks.replace(/\s+to\s+/gi, " a ");
}

// mesmo critério da coluna "compositores" da planilha (discogs_colecao.py)
const COMPOSER_RE = /written|compos|songwriter|lyrics|words by|music by|libretto|lyricist/i;

/** cópia com algo além do básico pra mostrar (estado do disco/capa, notas) */
function copyHasDetails(c: AlbumCopy): boolean {
  return !!(c.media_condition || c.sleeve_condition || c.notes);
}

/** Lado do LP (A1, B2.1, C3a → "Lado A"…) ou disco do CD duplo (1-3 → "Disco 1").
 * Posição em outro formato ("1", "Video 1") → null: a faixa só entra no
 * "disco inteiro". */
function sideOf(position: string): string | null {
  const p = position.trim();
  const side = /^([A-Za-z])(?=\d|\.|$)/.exec(p);
  if (side) return `Lado ${side[1].toUpperCase()}`;
  const disc = /^(\d+)-\d/.exec(p);
  if (disc) return `Disco ${disc[1]}`;
  return null;
}

interface PlayGroup {
  /** "Lado A", "Disco 1", "LP inteiro"… (confirmação e mensagem) */
  label: string;
  /** texto do botão: "o lado A", "o LP inteiro"… */
  button: string;
  tracks: AlbumTrack[];
}

/** Grupos para os botões de "ouvi de uma vez": cada lado/disco (só quando há
 * mais de um) e o disco inteiro. Só faixas tocáveis (sem heading/index). */
function playGroups(tracks: AlbumTrack[], media: string | null): PlayGroup[] {
  const playable = tracks.filter((t) => t.type_ === "track");
  if (playable.length === 0) return [];
  const bySide = new Map<string, AlbumTrack[]>();
  for (const t of playable) {
    const side = sideOf(t.position ?? "");
    if (!side) continue;
    if (!bySide.has(side)) bySide.set(side, []);
    bySide.get(side)!.push(t);
  }
  const groups: PlayGroup[] =
    bySide.size > 1
      ? [...bySide].map(([label, ts]) => ({ label, button: `o ${label.replace(/^\S+/, (w) => w.toLowerCase())}`, tracks: ts }))
      : [];
  const whole = media === "CD" ? "CD inteiro" : media === "Vinyl" ? "LP inteiro" : "Disco inteiro";
  groups.push({ label: whole, button: `o ${media === "CD" || media === "Vinyl" ? whole : "disco inteiro"}`, tracks: playable });
  return groups;
}

function durationText(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.round((seconds % 3600) / 60);
  return h > 0 ? `${h}h${String(m).padStart(2, "0")}` : `${m} min`;
}

function artistLabel(main: { name: string; role: string; join_relation: string }[]): string {
  return main.map((a) => (a.role ? `${a.name} (${a.role})` : a.name)).join(", ");
}

export function AlbumDetailModal({
  releaseId,
  onClose,
  onEdit,
}: {
  releaseId: number;
  onClose: () => void;
  onEdit: () => void;
}) {
  const { bump } = useRefresh();
  const { data, loading, error, reload } = useReloadableFetch(releaseId);
  const [pendingTrackId, setPendingTrackId] = useState<number | null>(null);
  // faixa cuja ficha técnica própria está aberta (ver track_artists no
  // backend) — janela separada, empilhada sobre a do álbum; a ficha técnica
  // geral do álbum (seção "Participantes" abaixo) continua sempre visível.
  const [creditsTrack, setCreditsTrack] = useState<AlbumTrack | null>(null);
  const [editingTrackId, setEditingTrackId] = useState<number | null>(null);

  async function registerPlay(track: AlbumTrack) {
    setPendingTrackId(track.track_id);
    try {
      const defaultCopy = data?.copies[0]?.instance_id;
      await api.registerPlay(track.track_id, defaultCopy);
      bump();
      await reload();
    } finally {
      setPendingTrackId(null);
    }
  }

  // botões "✔ Ouvi o lado A / o LP inteiro": registram todas as faixas do
  // grupo numa transação só (POST /api/plays/batch), depois de confirmar
  const [groupPending, setGroupPending] = useState<string | null>(null);
  const [groupMessage, setGroupMessage] = useState<string | null>(null);

  async function registerGroup(group: PlayGroup) {
    if (groupPending) return;
    const estimated = group.tracks.reduce((sum, t) => sum + (t.duration_seconds ?? 0), 0);
    const ok = window.confirm(
      `Marcar ${group.label} como ouvido?\n\n${group.tracks.length} faixas` +
        (estimated > 0 ? ` · cerca de ${durationText(estimated)}` : "") +
        "\n\nCada faixa ganha +1 execução.",
    );
    if (!ok) return;
    setGroupPending(group.label);
    setGroupMessage(null);
    try {
      const defaultCopy = data?.copies[0]?.instance_id;
      const r = await api.registerPlays(
        group.tracks.map((t) => t.track_id),
        defaultCopy,
      );
      setGroupMessage(`✔ ${group.label}: ${r.count} faixas registradas (${durationText(r.duration.total_seconds)})`);
      bump();
      await reload();
    } catch (e) {
      setGroupMessage(`Erro ao registrar: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setGroupPending(null);
    }
  }

  const groups = data ? playGroups(data.tracks, data.media_type) : [];

  return (
    <>
      <Modal title={data?.release.title ?? "Álbum"} onClose={onClose}>
        {loading && <p className="loading-state">Carregando...</p>}
        {error && <p className="error-state">Erro ao carregar álbum: {error}</p>}
        {data && (
          <div className="album-detail">
            <div className="album-detail-summary">
              <div className="album-detail-artists">{artistLabel(data.main_artists) || "Artista desconhecido"}</div>
              <div className="album-detail-year-media">
                {data.release.year ?? "—"}
                {data.release.original_year && data.release.original_year !== data.release.year && (
                  <span title="Ano do lançamento original">(orig. {data.release.original_year})</span>
                )}
                <MediaBadge media={data.media_type} />
              </div>
              {data.play_stats.play_count > 0 && (
                <div className="album-detail-plays">
                  ▶ {data.play_stats.play_count} execuções · {data.play_stats.duration.hours}h
                  {String(data.play_stats.duration.minutes).padStart(2, "0")}
                </div>
              )}
              {data.copies.length > 1 && <div className="album-detail-copies">{data.copies.length} cópias na coleção</div>}
              <button className="stats-history-btn album-detail-edit" onClick={onEdit}>
                ✏️ Editar
              </button>
            </div>

            {(data.genres.length > 0 || data.styles.length > 0) && (
              <div className="album-detail-tags">
                {[...data.genres, ...data.styles].map((g) => (
                  <span key={g} className="album-detail-tag">
                    {g}
                  </span>
                ))}
              </div>
            )}

            <h3 className="section-title">Faixas</h3>
            {groups.length > 0 && (
              <div className="album-detail-listened">
                {groups.map((g) => (
                  <button
                    key={g.label}
                    className="album-detail-listened-btn"
                    onClick={() => registerGroup(g)}
                    disabled={groupPending !== null}
                  >
                    {groupPending === g.label ? "Registrando…" : `✔ Ouvi ${g.button}`}
                  </button>
                ))}
              </div>
            )}
            {groupMessage && <p className="album-detail-hint">{groupMessage}</p>}
            <p className="album-detail-hint">Toque em “✔ Ouvi” depois que a faixa tocar inteira; no nome, abre a ficha.</p>
            <ul>
              {data.tracks.map((t) => {
                const hasCredits = !!t.credits && t.credits.length > 0;
                return (
                  <TrackRow
                    key={t.track_id}
                    position={t.position}
                    title={t.title}
                    duration={t.duration}
                    durationEstimated={t.duration_estimated}
                    subtitle={t.track_artists ?? undefined}
                    playCount={t.play_count}
                    playable={t.type_ === "track"}
                    onRegisterPlay={() => registerPlay(t)}
                    hasCredits={hasCredits}
                    onClickRow={() => setCreditsTrack(t)}
                  />
                );
              })}
            </ul>
            {pendingTrackId !== null && <p className="album-detail-hint">Registrando execução...</p>}

            {data.participants.length > 0 && (
              <>
                <h3 className="section-title">Participantes</h3>
                <ul className="album-detail-credits">
                  {data.participants.map((p, i) => (
                    <li key={i}>
                      <span className="album-detail-credit-name">{p.name}</span>
                      <span className="album-detail-credit-role">
                        {p.role}
                        {p.tracks && <span className="album-detail-credit-tracks"> · faixas {tracksLabel(p.tracks)}</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}

            {data.copies.some(copyHasDetails) && (
              <>
                <h3 className="section-title">{data.copies.length > 1 ? "Minhas cópias" : "Minha cópia"}</h3>
                <ul className="album-detail-credits">
                  {data.copies.filter(copyHasDetails).map((c) => (
                    <li key={c.instance_id} className="album-detail-copy">
                      <span className="album-detail-credit-name">
                        {[c.media_condition && `Disco: ${c.media_condition}`, c.sleeve_condition && `Capa: ${c.sleeve_condition}`]
                          .filter(Boolean)
                          .join(" · ") || c.folder_name}
                      </span>
                      {c.notes && <span className="album-detail-copy-notes">{c.notes}</span>}
                    </li>
                  ))}
                </ul>
              </>
            )}

            {data.labels.length > 0 && (
              <>
                <h3 className="section-title">Selo</h3>
                <p className="album-detail-labels">{data.labels.map((l) => `${l.name}${l.catno ? ` (${l.catno})` : ""}`).join(", ")}</p>
              </>
            )}
          </div>
        )}
      </Modal>

      {creditsTrack && (
        <Modal title={creditsTrack.title} onClose={() => setCreditsTrack(null)}>
          <div className="album-detail-track-sheet">
            <div className="album-detail-track-meta">
              {[creditsTrack.position, creditsTrack.duration, creditsTrack.section, creditsTrack.work].filter(Boolean).join(" · ")}
            </div>
            <div className="album-detail-artists">
              {creditsTrack.track_artists || artistLabel(data?.main_artists ?? []) || "—"}
            </div>
            {(() => {
              const credits = creditsTrack.credits ?? [];
              const composers = [...new Set(credits.filter((c) => COMPOSER_RE.test(c.role ?? "")).map((c) => c.name))];
              return (
                <>
                  {composers.length > 0 && (
                    <>
                      <h3 className="section-title">Compositores</h3>
                      <p className="album-detail-labels">{composers.join(", ")}</p>
                    </>
                  )}
                  <h3 className="section-title">Ficha técnica da faixa</h3>
                  {credits.length === 0 ? (
                    <p className="empty-state">Sem créditos cadastrados para esta faixa.</p>
                  ) : (
                    <ul className="album-detail-credits">
                      {credits.map((c, i) => (
                        <li key={i}>
                          <span className="album-detail-credit-name">{c.name}</span>
                          <span className="album-detail-credit-role">{c.role}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              );
            })()}
            <button className="stats-history-btn album-detail-edit" onClick={() => setEditingTrackId(creditsTrack.track_id)}>
              ✏️ Editar faixa
            </button>
          </div>
        </Modal>
      )}

      {editingTrackId !== null && (
        <TrackEditorModal
          trackId={editingTrackId}
          onClose={() => setEditingTrackId(null)}
          onSaved={async () => {
            setEditingTrackId(null);
            setCreditsTrack(null);
            await reload();
          }}
        />
      )}
    </>
  );
}

// hook local: encapsula fetch + reload manual (precisa recarregar o álbum
// inteiro depois de registrar uma execução, pra atualizar play_count por faixa)
function useReloadableFetch(releaseId: number) {
  const { refreshKey } = useRefresh();
  const [nonce, setNonce] = useState(0);
  const state = useFetch(() => api.albumDetail(releaseId), [releaseId, nonce, refreshKey]);
  return { ...state, reload: async () => setNonce((n) => n + 1) };
}
