import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import { useRefresh } from "../hooks/useRefresh";
import { Modal } from "../components/Modal";
import { ItemList, TextField } from "../components/FormFields";
import type { EditorTrackCredit, EditorTrackFull, TrackEditInput } from "../api/types";
import "./EditorModal.css";

/** Janela "Editar faixa" (aberta pela ficha da faixa no detalhe do álbum):
 * tudo de UMA faixa — posição, título, duração, seção, obra, artista da
 * faixa, compositores e ficha técnica. Grava por PUT /api/editor/tracks/{id}
 * (backend/app/routers/editor.py): em álbum do Discogs, o que mudar vira
 * correção sua e sobrevive às atualizações da coleção. */

// mesmo critério do script da planilha (discogs_colecao.py, RE_COMPOSITOR)
const COMPOSER_RE = /written|compos|songwriter|lyrics|words by|music by|libretto|lyricist/i;
const COMPOSER_ROLES = ["Written-By", "Composed By", "Music By", "Lyrics By", "Words By", "Songwriter"];
const DURATION_RE = /^\d+(:\d{1,2}){0,2}$/;

const FIELD_LABELS: Record<string, string> = {
  position: "posição",
  title: "título",
  duration: "duração",
  section: "seção",
  work: "obra",
  artists: "artista",
  credits: "créditos",
};

export function TrackEditorModal({ trackId, onClose, onSaved }: { trackId: number; onClose: () => void; onSaved: () => void }) {
  const { bump } = useRefresh();
  const [track, setTrack] = useState<EditorTrackFull | null>(null);
  const [draft, setDraft] = useState<TrackEditInput | null>(null);
  const [composers, setComposers] = useState<EditorTrackCredit[]>([]);
  const [others, setOthers] = useState<EditorTrackCredit[]>([]);
  const [roles, setRoles] = useState<string[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.editorOptions().then((o) => setRoles(o.roles)).catch(() => setRoles([]));
    api
      .editorTrack(trackId)
      .then((t) => {
        setTrack(t);
        setDraft({
          position: t.position,
          title: t.title,
          duration: t.duration,
          section: t.section,
          work: t.work,
          artists: t.artists,
          credits: t.credits,
        });
        setComposers(t.credits.filter((c) => COMPOSER_RE.test(c.role ?? "")));
        setOthers(t.credits.filter((c) => !COMPOSER_RE.test(c.role ?? "")));
      })
      .catch((err) => setLoadError(errorMessage(err)));
  }, [trackId]);

  function patch(p: Partial<TrackEditInput>) {
    setDraft((d) => (d ? { ...d, ...p } : d));
  }

  async function save() {
    if (!draft) return;
    if (!draft.title.trim()) return setError("A faixa precisa de título.");
    if (draft.duration?.trim() && !DURATION_RE.test(draft.duration.trim()))
      return setError("Duração inválida — use m:ss (ex.: 3:45).");
    const credits = [
      ...composers.map((c) => ({ ...c, role: c.role?.trim() || "Written-By" })),
      ...others,
    ].filter((c) => c.name.trim());
    setSaving(true);
    setError(null);
    try {
      await api.updateTrack(trackId, { ...draft, artists: draft.artists.filter((a) => a.name.trim()), credits });
      bump();
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  async function restore() {
    if (!window.confirm("Voltar esta faixa aos dados do Discogs? Apaga as suas correções dela. O histórico de audição não é afetado."))
      return;
    setSaving(true);
    setError(null);
    try {
      await api.restoreTrack(trackId);
      bump();
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  const footer = (
    <>
      <button className="form-btn form-btn-secondary" onClick={onClose} disabled={saving}>
        Cancelar
      </button>
      <button className="form-btn" onClick={save} disabled={saving || !draft}>
        {saving ? "Salvando..." : "Salvar"}
      </button>
    </>
  );

  return (
    <Modal title="Editar faixa" onClose={onClose} footer={footer}>
      {loadError && <p className="error-state">Erro ao carregar faixa: {loadError}</p>}
      {!draft && !loadError && <p className="loading-state">Carregando...</p>}
      {draft && track && (
        <div className="form-stack">
          {!track.manual && (
            <p className="editor-warning">
              O que você alterar aqui fica guardado como correção sua e continua valendo depois de cada atualização da
              coleção pelo Discogs.
              {track.corrected_fields.length > 0 &&
                ` Já corrigido por você: ${track.corrected_fields.map((f) => FIELD_LABELS[f] ?? f).join(", ")}.`}
            </p>
          )}
          <datalist id="track-roles">{roles.map((r) => <option key={r} value={r} />)}</datalist>
          <datalist id="track-composer-roles">{COMPOSER_ROLES.map((r) => <option key={r} value={r} />)}</datalist>

          <h3 className="section-title">Faixa</h3>
          <div className="form-row">
            <TextField label="Pos." value={draft.position ?? ""} small onChange={(position) => patch({ position })} />
            <TextField label="Título *" value={draft.title} onChange={(title) => patch({ title })} />
          </div>
          <div className="form-row">
            <TextField
              label="Duração (m:ss)"
              value={draft.duration ?? ""}
              inputMode="numeric"
              placeholder="3:45"
              onChange={(duration) => patch({ duration })}
            />
            {track.play_count > 0 && <span className="editor-track-plays">▶ {track.play_count} execuções</span>}
          </div>
          <TextField label="Seção" value={draft.section ?? ""} placeholder="ex.: Lado A, Disco 2" onChange={(section) => patch({ section })} />
          <TextField label="Obra" value={draft.work ?? ""} placeholder="ex.: Sinfonia nº 9" onChange={(work) => patch({ work })} />

          <h3 className="section-title">Artista da faixa</h3>
          <ItemList
            items={draft.artists}
            onChange={(artists) => patch({ artists })}
            newItem={() => ({ artist_id: null, name: "", join_relation: null })}
            addLabel="＋ artista"
            render={(a, set) => (
              <TextField label="Nome" value={a.name} onChange={(name) => set({ name, artist_id: null, anv: null })} />
            )}
          />
          {draft.artists.length === 0 && (
            <p className="form-hint">Sem artista próprio: a faixa aparece com o artista do álbum ({track.album_artist ?? "—"}).</p>
          )}

          <h3 className="section-title">Compositores</h3>
          <ItemList
            items={composers}
            onChange={setComposers}
            newItem={() => ({ artist_id: null, name: "", role: "Written-By" })}
            addLabel="＋ compositor"
            render={(c, set) => (
              <div className="form-row">
                <TextField label="Nome" value={c.name} onChange={(name) => set({ name, artist_id: null, anv: null })} />
                <TextField label="Função" value={c.role ?? ""} list="track-composer-roles" onChange={(role) => set({ role })} />
              </div>
            )}
          />

          <h3 className="section-title">Ficha técnica da faixa</h3>
          <ItemList
            items={others}
            onChange={setOthers}
            newItem={() => ({ artist_id: null, name: "", role: "" })}
            addLabel="＋ participante"
            render={(c, set) => (
              <>
                <TextField label="Nome" value={c.name} onChange={(name) => set({ name, artist_id: null, anv: null })} />
                <TextField label="Participação" value={c.role ?? ""} list="track-roles" placeholder="Bass, Producer..." onChange={(role) => set({ role })} />
              </>
            )}
          />

          {track.inherited.length > 0 && (
            <>
              <h3 className="section-title">Também na ficha (vêm do álbum)</h3>
              <ul className="album-detail-credits">
                {track.inherited.map((c, i) => (
                  <li key={i}>
                    <span className="album-detail-credit-name">{c.name}</span>
                    <span className="album-detail-credit-role">{c.role}</span>
                  </li>
                ))}
              </ul>
              <p className="form-hint">
                Esses créditos valem para esta e outras faixas — edite em "Editar álbum" › Participantes (campo Faixas).
              </p>
            </>
          )}

          {error && <p className="form-error">{error}</p>}

          {!track.manual && track.corrected_fields.length > 0 && (
            <button className="form-btn form-btn-secondary editor-delete-btn" onClick={restore} disabled={saving}>
              ↩︎ Voltar esta faixa aos dados do Discogs
            </button>
          )}
        </div>
      )}
    </Modal>
  );
}
