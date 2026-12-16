import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import { Modal } from "../components/Modal";
import { SearchBar } from "../components/SearchBar";
import { AlbumCard } from "../components/AlbumCard";
import { CoverField, ItemList, ListTextField, TextField } from "../components/FormFields";
import { TrackEditorModal } from "./TrackEditorModal";
import type { EditorCopy, EditorOptions, EditorReleaseInput, EditorTrack } from "../api/types";
import "./EditorModal.css";

/** Tela de cadastro/edição de dados (botão ✏️ da topbar, ou "Editar" no
 * detalhe do álbum). Duas janelas: a lista pra escolher o álbum (ou criar
 * um novo) e o formulário com todos os dados dele. Grava pela API
 * /api/editor (backend/app/routers/editor.py) — ver regras lá e no CLAUDE.md.
 *
 * `releaseId` definido abre direto no formulário daquele álbum; fechar o
 * formulário então fecha a tela inteira (volta pro detalhe do álbum). */
export function EditorModal({
  releaseId,
  onClose,
  onDeleted,
}: {
  releaseId?: number;
  onClose: () => void;
  onDeleted?: (releaseId: number) => void;
}) {
  // undefined = lista; null = álbum novo; número = editando esse álbum
  const [editing, setEditing] = useState<number | null | undefined>(releaseId);
  const startedFromAlbum = releaseId !== undefined;

  function closeForm() {
    if (startedFromAlbum) onClose();
    else setEditing(undefined);
  }

  if (editing !== undefined) {
    return (
      <EditorForm
        releaseId={editing}
        onCancel={closeForm}
        onSaved={closeForm}
        onDeleted={(id) => {
          onDeleted?.(id);
          closeForm();
        }}
      />
    );
  }
  return <EditorList onClose={onClose} onPick={setEditing} />;
}

// --- lista: escolher o álbum a editar -------------------------------------

function EditorList({ onClose, onPick }: { onClose: () => void; onPick: (id: number | null) => void }) {
  const { refreshKey } = useRefresh();
  const [q, setQ] = useState("");
  const { data, loading, error } = useFetch(() => api.albums({ q, limit: 200 }), [q, refreshKey]);

  return (
    <Modal title="Editar dados" onClose={onClose}>
      <div className="editor-list-actions">
        <SearchBar value={q} onChange={setQ} placeholder="Álbum ou artista..." />
        <button className="form-add-btn editor-new-btn" onClick={() => onPick(null)}>
          ＋ Novo álbum
        </button>
      </div>
      {loading && !data && <p className="loading-state">Carregando...</p>}
      {error && <p className="error-state">Erro ao carregar: {error}</p>}
      {data && data.items.length === 0 && <p className="empty-state">Nenhum álbum encontrado.</p>}
      <div className="screen-list">
        {data?.items.map((a) => (
          <AlbumCard key={a.release_id} album={a} onClick={() => onPick(a.release_id)} />
        ))}
      </div>
    </Modal>
  );
}

// --- formulário: todos os dados de um álbum -------------------------------

const EMPTY_RELEASE: EditorReleaseInput = {
  title: "",
  year: null,
  original_year: null,
  country: null,
  released: null,
  notes: null,
  cover_url: null,
  artists: [{ artist_id: null, name: "", role: null, join_relation: null }],
  extraartists: [],
  labels: [],
  formats: [{ name: "Vinyl", qty: "1", text: null, descriptions: ["LP", "Album"] }],
  genres: [],
  styles: [],
  companies: [],
  identifiers: [],
  tracks: [],
};

const DURATION_RE = /^\d+(:\d{1,2}){0,2}$/;

/** Graduações padrão do Discogs pro estado do disco e da capa. */
const CONDITIONS = [
  "Mint (M)",
  "Near Mint (NM or M-)",
  "Very Good Plus (VG+)",
  "Very Good (VG)",
  "Good Plus (G+)",
  "Good (G)",
  "Fair (F)",
  "Poor (P)",
];
const SLEEVE_EXTRA = ["Generic", "Not Graded", "No Cover"];

function EditorForm({
  releaseId,
  onCancel,
  onSaved,
  onDeleted,
}: {
  releaseId: number | null;
  onCancel: () => void;
  onSaved: () => void;
  onDeleted: (id: number) => void;
}) {
  const { bump } = useRefresh();
  const isNew = releaseId === null;
  const [draft, setDraft] = useState<EditorReleaseInput | null>(isNew ? EMPTY_RELEASE : null);
  const [manual, setManual] = useState(isNew);
  const [correctionsCount, setCorrectionsCount] = useState(0);
  // faixa aberta na janela "Editar faixa" (compositores, ficha técnica...)
  const [trackEditing, setTrackEditing] = useState<number | null>(null);
  const [options, setOptions] = useState<EditorOptions | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.editorOptions().then(setOptions).catch(() => setOptions(null));
    if (releaseId === null) return;
    api
      .editorRelease(releaseId)
      .then((r) => {
        setDraft(r);
        setManual(r.manual);
        setCorrectionsCount(r.corrections_count);
      })
      .catch((err) => setLoadError(errorMessage(err)));
  }, [releaseId]);

  function patch(p: Partial<EditorReleaseInput>) {
    setDraft((d) => (d ? { ...d, ...p } : d));
  }

  async function save() {
    if (!draft) return;
    if (!draft.title.trim()) return setError("Informe o título do álbum.");
    const badTrack = draft.tracks.find((t) => t.duration?.trim() && !DURATION_RE.test(t.duration.trim()));
    if (badTrack) return setError(`Duração inválida em "${badTrack.title || "faixa sem título"}" — use m:ss (ex.: 3:45).`);
    if (draft.tracks.some((t) => !t.title.trim())) return setError("Toda faixa precisa de título.");

    setSaving(true);
    setError(null);
    try {
      if (isNew) await api.createRelease(draft);
      else await api.updateRelease(releaseId, draft);
      bump();
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (releaseId === null) return;
    const warning = manual
      ? "Excluir este álbum definitivamente?"
      : "Excluir este álbum? Ele veio do Discogs — se ainda estiver na sua coleção lá, volta na próxima atualização.";
    if (!window.confirm(warning)) return;
    setSaving(true);
    setError(null);
    try {
      await api.deleteRelease(releaseId);
      bump();
      onDeleted(releaseId);
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  async function restoreFromDiscogs() {
    if (releaseId === null) return;
    if (
      !window.confirm(
        `Voltar este álbum aos dados do Discogs? Apaga as ${correctionsCount} correção(ões) suas dele, das faixas e das cópias. O histórico de audição não é afetado.`,
      )
    )
      return;
    setSaving(true);
    setError(null);
    try {
      await api.restoreRelease(releaseId);
      bump();
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  /** Depois de salvar na janela da faixa: atualiza só as faixas do
   * formulário (posição/título/duração podem ter mudado lá), sem perder o
   * que já foi alterado no resto do álbum e ainda não foi salvo. */
  async function afterTrackSaved() {
    setTrackEditing(null);
    if (releaseId === null) return;
    try {
      const fresh = await api.editorRelease(releaseId);
      setDraft((d) => (d ? { ...d, tracks: fresh.tracks } : d));
      setCorrectionsCount(fresh.corrections_count);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  function patchCopy(instanceId: number, p: Partial<EditorCopy>) {
    setDraft((d) => (d ? { ...d, copies: d.copies?.map((c) => (c.instance_id === instanceId ? { ...c, ...p } : c)) } : d));
  }

  const footer = (
    <>
      <button className="form-btn form-btn-secondary" onClick={onCancel} disabled={saving}>
        Cancelar
      </button>
      <button className="form-btn" onClick={save} disabled={saving || !draft}>
        {saving ? "Salvando..." : "Salvar"}
      </button>
    </>
  );

  return (
    <>
      <Modal title={isNew ? "Novo álbum" : "Editar álbum"} onClose={onCancel} footer={footer}>
        {loadError && <p className="error-state">Erro ao carregar álbum: {loadError}</p>}
        {!draft && !loadError && <p className="loading-state">Carregando...</p>}
        {draft && (
          <div className="form-stack">
            {!manual && (
              <p className="editor-warning">
                Este álbum veio do Discogs: o que você alterar aqui fica guardado como correção sua e continua valendo
                depois de cada atualização da coleção. Só faixa excluída volta, se ainda existir no Discogs. O histórico
                de audição nunca é afetado.
              </p>
            )}

            <datalist id="editor-formats">{options?.formats.map((f) => <option key={f} value={f} />)}</datalist>
            <datalist id="editor-roles">{options?.roles.map((r) => <option key={r} value={r} />)}</datalist>

            <h3 className="section-title">Dados gerais</h3>
            <TextField label="Título *" value={draft.title} onChange={(title) => patch({ title })} />
            <div className="form-row">
              <TextField
                label="Ano"
                value={draft.year?.toString() ?? ""}
                inputMode="numeric"
                onChange={(v) => patch({ year: v.replace(/\D/g, "") ? Number(v.replace(/\D/g, "")) : null })}
              />
              <TextField
                label="Ano original"
                value={draft.original_year?.toString() ?? ""}
                inputMode="numeric"
                onChange={(v) => patch({ original_year: v.replace(/\D/g, "") ? Number(v.replace(/\D/g, "")) : null })}
              />
            </div>
            <TextField label="País" value={draft.country ?? ""} onChange={(country) => patch({ country })} />
            <TextField
              label="Data de lançamento"
              value={draft.released ?? ""}
              placeholder="ex.: 1977-11-01"
              onChange={(released) => patch({ released })}
            />
            <CoverField value={draft.cover_url ?? ""} onChange={(cover_url) => patch({ cover_url })} />
            <label className="form-field">
              <span>Observações</span>
              <textarea
                className="form-input"
                rows={3}
                value={draft.notes ?? ""}
                onChange={(e) => patch({ notes: e.target.value })}
              />
            </label>

            <h3 className="section-title">Formato</h3>
            <ItemList
              items={draft.formats}
              onChange={(formats) => patch({ formats })}
              newItem={() => ({ name: "", qty: "1", text: null, descriptions: [] })}
              addLabel="＋ formato"
              render={(f, set) => (
                <>
                  <div className="form-row">
                    <TextField label="Mídia (Vinyl, CD...)" value={f.name} list="editor-formats" onChange={(name) => set({ name })} />
                    <TextField label="Qtd." value={f.qty ?? ""} inputMode="numeric" small onChange={(qty) => set({ qty })} />
                  </div>
                  <TextField
                    label="Descrição (separe por vírgula)"
                    value={f.descriptions.join(", ")}
                    placeholder="LP, Album, Reissue"
                    onChange={(v) => set({ descriptions: v.split(",").map((s) => s.trimStart()) })}
                  />
                  <TextField label="Detalhe" value={f.text ?? ""} placeholder="ex.: 180g" onChange={(text) => set({ text })} />
                </>
              )}
            />
            <p className="form-hint">A primeira mídia define se as execuções contam como vinil (agulha) ou CD.</p>

            <h3 className="section-title">Artistas principais</h3>
            <ItemList
              items={draft.artists}
              onChange={(artists) => patch({ artists })}
              newItem={() => ({ artist_id: null, name: "", role: null, join_relation: null })}
              addLabel="＋ artista"
              render={(a, set) => (
                <TextField label="Nome" value={a.name} onChange={(name) => set({ name, artist_id: null, anv: null })} />
              )}
            />

            <h3 className="section-title">Participantes</h3>
            <ItemList
              items={draft.extraartists}
              onChange={(extraartists) => patch({ extraartists })}
              newItem={() => ({ artist_id: null, name: "", role: null, tracks: null })}
              addLabel="＋ participante"
              render={(a, set) => (
                <>
                  <TextField label="Nome" value={a.name} onChange={(name) => set({ name, artist_id: null, anv: null })} />
                  <div className="form-row">
                    <TextField label="Participação" value={a.role ?? ""} list="editor-roles" onChange={(role) => set({ role })} />
                    <TextField label="Faixas" value={a.tracks ?? ""} placeholder="A1 to A3" small onChange={(tracks) => set({ tracks })} />
                  </div>
                </>
              )}
            />

            <h3 className="section-title">Selo</h3>
            <ItemList
              items={draft.labels}
              onChange={(labels) => patch({ labels })}
              newItem={() => ({ name: "", catno: null })}
              addLabel="＋ selo"
              render={(l, set) => (
                <div className="form-row">
                  <TextField label="Nome" value={l.name} onChange={(name) => set({ name })} />
                  <TextField label="Catálogo" value={l.catno ?? ""} small onChange={(catno) => set({ catno })} />
                </div>
              )}
            />

            <h3 className="section-title">Empresas</h3>
            <ItemList
              items={draft.companies}
              onChange={(companies) => patch({ companies })}
              newItem={() => ({ name: "", entity_type_name: null })}
              addLabel="＋ empresa"
              render={(c, set) => (
                <>
                  <TextField label="Nome" value={c.name} onChange={(name) => set({ name })} />
                  <TextField
                    label="Função"
                    value={c.entity_type_name ?? ""}
                    placeholder="Pressed By, Recorded At..."
                    onChange={(entity_type_name) => set({ entity_type_name })}
                  />
                </>
              )}
            />

            <h3 className="section-title">Identificadores</h3>
            <ItemList
              items={draft.identifiers}
              onChange={(identifiers) => patch({ identifiers })}
              newItem={() => ({ type: null, description: null, value: "" })}
              addLabel="＋ identificador"
              render={(i, set) => (
                <>
                  <div className="form-row">
                    <TextField label="Tipo" value={i.type ?? ""} placeholder="Barcode, Matrix..." onChange={(type) => set({ type })} />
                    <TextField label="Detalhe" value={i.description ?? ""} small onChange={(description) => set({ description })} />
                  </div>
                  <TextField label="Valor" value={i.value} onChange={(value) => set({ value })} />
                </>
              )}
            />

            <h3 className="section-title">Gêneros e estilos</h3>
            <ListTextField label="Gêneros (separe por vírgula)" values={draft.genres} onChange={(genres) => patch({ genres })} />
            <ListTextField label="Estilos (separe por vírgula)" values={draft.styles} onChange={(styles) => patch({ styles })} />

            <h3 className="section-title">Faixas</h3>
            <ItemList
              items={draft.tracks}
              onChange={(tracks) => patch({ tracks })}
              newItem={(): EditorTrack => ({ track_id: null, position: "", type_: "track", title: "", duration: "" })}
              addLabel="＋ faixa"
              canRemove={(t) => !t.play_count}
              render={(t, set) => (
                <>
                  <div className="form-row">
                    <TextField label="Pos." value={t.position ?? ""} small onChange={(position) => set({ position })} />
                    <TextField label="Título" value={t.title} onChange={(title) => set({ title })} />
                  </div>
                  <div className="form-row">
                    <TextField
                      label="Duração (m:ss)"
                      value={t.duration ?? ""}
                      inputMode="numeric"
                      placeholder="3:45"
                      onChange={(duration) => set({ duration })}
                    />
                    {!!t.play_count && <span className="editor-track-plays">▶ {t.play_count} — não pode ser excluída</span>}
                  </div>
                  {t.track_id !== null && t.type_ === "track" && (
                    <button className="form-add-btn editor-track-sheet-btn" onClick={() => setTrackEditing(t.track_id)}>
                      ✏️ Compositores e ficha técnica
                    </button>
                  )}
                </>
              )}
            />
            <p className="form-hint">
              Faixa nova entra sempre no fim da lista. Salve o álbum antes de abrir a ficha técnica de uma faixa nova.
            </p>

            {draft.copies && draft.copies.length > 0 && (
              <>
                <h3 className="section-title">{draft.copies.length > 1 ? "Minhas cópias" : "Minha cópia"}</h3>
                <datalist id="editor-conditions">{CONDITIONS.map((c) => <option key={c} value={c} />)}</datalist>
                <datalist id="editor-sleeve-conditions">
                  {[...CONDITIONS, ...SLEEVE_EXTRA].map((c) => <option key={c} value={c} />)}
                </datalist>
                {draft.copies.map((c, i) => (
                  <div className="form-item" key={c.instance_id}>
                    {draft.copies!.length > 1 && <span className="form-hint">Cópia {i + 1}</span>}
                    <div className="form-row">
                      <TextField label="Disco" value={c.media_condition ?? ""} list="editor-conditions"
                        onChange={(media_condition) => patchCopy(c.instance_id, { media_condition })} />
                      <TextField label="Capa" value={c.sleeve_condition ?? ""} list="editor-sleeve-conditions"
                        onChange={(sleeve_condition) => patchCopy(c.instance_id, { sleeve_condition })} />
                    </div>
                    <div className="form-row">
                      <TextField label="Pasta" value={c.folder_name ?? ""} onChange={(folder_name) => patchCopy(c.instance_id, { folder_name })} />
                      <TextField label="Nota (0–5)" value={c.user_rating?.toString() ?? ""} inputMode="numeric" small
                        onChange={(v) => {
                          const n = Number(v.replace(/\D/g, "").slice(0, 1));
                          patchCopy(c.instance_id, { user_rating: v.trim() ? Math.min(n, 5) : null });
                        }} />
                    </div>
                    <label className="form-field">
                      <span>Notas</span>
                      <textarea className="form-input" rows={2} value={c.notes ?? ""}
                        onChange={(e) => patchCopy(c.instance_id, { notes: e.target.value })} />
                    </label>
                  </div>
                ))}
              </>
            )}

            {error && <p className="form-error">{error}</p>}

            {!isNew && !manual && correctionsCount > 0 && (
              <button className="form-btn form-btn-secondary editor-delete-btn" onClick={restoreFromDiscogs} disabled={saving}>
                ↩︎ Voltar aos dados do Discogs ({correctionsCount} correção{correctionsCount > 1 ? "ões" : ""})
              </button>
            )}
            {!isNew && (
              <button className="form-btn form-btn-danger editor-delete-btn" onClick={remove} disabled={saving}>
                Excluir álbum
              </button>
            )}
          </div>
        )}
      </Modal>
      {/* fora do Modal do álbum (irmã dele), pra cobrir a tela inteira por cima */}
      {trackEditing !== null && (
        <TrackEditorModal trackId={trackEditing} onClose={() => setTrackEditing(null)} onSaved={afterTrackSaved} />
      )}
    </>
  );
}
