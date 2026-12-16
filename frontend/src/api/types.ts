// Tipos espelhando as respostas da API (backend/app/routers/*.py).
// Mantenha isso em sincronia manualmente ao mudar um endpoint — é o único
// "contrato" entre front e back, então qualquer mudança de schema de resposta
// no backend deve vir acompanhada da mudança aqui.

export interface Duration {
  hours: number;
  minutes: number;
  seconds: number;
  total_seconds: number;
}

export interface TopbarStats {
  needle: Duration;
  vinyl_tracks_played: number;
  cd_tracks_played: number;
  total_tracks_played: number;
  total: Duration;
  laser: Duration; // tempo do laser (só CD)
}

export interface CollectionSummary {
  total_albums: number;
  total_titles: number;
  total_duration: Duration;
}

/** Agulha (vinil) ou laser (CD): a mesma estrutura nos dois
 * (backend/app/utils/wear_parts.py). */
export interface WearPartInfo {
  id: number;
  model: string | null;
  useful_life_minutes: number;
  replaced_at: string; // "YYYY-MM-DD"
  prior_usage_seconds: number; // uso lançado manualmente, de antes do cadastro
  used: Duration;
  used_estimated: boolean; // algum play somado aqui usou duração estimada (faixa sem duration no Discogs)
  remaining: Duration;
  remaining_minutes: number; // pode ser negativo: vida útil vencida
  expired: boolean;
}

export interface RegisterWearPartInput {
  model: string | null;
  useful_life_minutes: number;
  replaced_at: string; // "YYYY-MM-DD"
  prior_usage_seconds: number;
}

export interface AlbumListItem {
  release_id: number;
  title: string;
  year: number | null;
  artist_names: string | null;
  media_type: string | null;
  copies: number;
  play_count: number;
  cover_url: string | null;
}

export interface ArtistListItem {
  artist_id: number;
  name: string;
  album_count: number;
  play_count: number;
}

export interface TrackCredit {
  name: string;
  role: string;
}

export interface AlbumTrack {
  track_id: number;
  position: string;
  type_: string;
  title: string;
  duration: string | null;
  duration_seconds: number | null;
  /** true quando o Discogs não cadastrou a duração dessa faixa e o valor
   * acima é estimado (média das faixas do álbum que têm duração) — a UI
   * mostra esse tempo em vermelho pra deixar claro que não é um dado real. */
  duration_estimated: boolean;
  sort_order: number;
  /** título do cabeçalho ("Disco 1", "Lado A") sob o qual a faixa está */
  section: string | null;
  /** título da obra/medley (linha "index") da qual a faixa faz parte */
  work: string | null;
  /** artista(s) da própria faixa, quando diferente do álbum (coletâneas) */
  track_artists: string | null;
  play_count: number;
  last_played_at: string | null;
  credits: TrackCredit[] | null;
  play_duration: Duration;
}

export interface ReleaseArtist {
  artist_id: number | null;
  name: string;
  anv: string;
  role: string;
  join_relation: string;
  position: number;
}

export interface Participant {
  artist_id: number | null;
  name: string;
  role: string;
  tracks: string;
}

export interface AlbumCopy {
  instance_id: number;
  folder_id: number | null;
  folder_name: string | null;
  date_added: string | null;
  user_rating: number | null;
  media_condition: string | null;
  sleeve_condition: string | null;
  notes: string | null;
}

export interface AlbumDetail {
  release: {
    id: number;
    title: string;
    year: number | null;
    original_year: number | null;
    country: string | null;
    notes: string | null;
    discogs_uri: string | null;
    rating_average: number | null;
    rating_count: number | null;
  };
  media_type: string | null;
  main_artists: ReleaseArtist[];
  participants: Participant[];
  labels: { name: string; catno: string }[];
  formats: { name: string; qty: string; text: string; descriptions: string[] }[];
  genres: string[];
  styles: string[];
  copies: AlbumCopy[];
  tracks: AlbumTrack[];
  play_stats: { play_count: number; duration: Duration };
}

export interface ArtistDetail {
  artist: { artist_id: number; name: string } | null;
  albums: AlbumListItem[];
  play_stats: { play_count: number; duration: Duration };
}

export interface TrackSearchItem {
  track_id: number;
  position: string;
  title: string;
  duration: string | null;
  release_id: number;
  release_title: string;
  artist_names: string | null;
  media_type: string | null;
  play_count: number;
}

export interface TopItem {
  release_id?: number;
  track_id?: number;
  artist_id?: number;
  title?: string;
  artist_name?: string;
  release_title?: string;
  artist_names?: string;
  play_count: number;
  duration: Duration;
}

export interface RegisterPlayResponse {
  play_id: number;
  played_at: string;
  media_type: string;
  duration_seconds: number | null;
  track_stats: { play_count: number; duration: Duration };
}

export interface RegisterPlaysResponse {
  plays: Omit<RegisterPlayResponse, "track_stats">[];
  count: number;
  duration: Duration;
}

export interface PlayEvent {
  play_id: number;
  played_at: string;
  media_type: string;
  duration_seconds: number | null;
  track_id: number;
  track_title: string;
  position: string;
  release_id: number;
  release_title: string;
  artist_names: string | null;
}

/** Rotina de "baixar do Discogs e substituir a coleção" — ver
 * backend/app/routers/admin.py. Só fica `available: true` quando o backend
 * está rodando localmente (nunca em produção) com DISCOGS_TOKEN configurado. */
export interface RefreshCollectionStatus {
  status: "idle" | "running" | "done" | "error";
  progress: { current: number; total: number } | null;
  result: { imported: number; skipped: number; copies: number } | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  available: boolean;
}

// --- tela de cadastro/edição (backend/app/routers/editor.py) ---

export interface EditorArtist {
  artist_id: number | null;
  name: string;
  /** nome como aparece no disco (Discogs); limpo ao editar o nome */
  anv?: string | null;
  role: string | null;
  join_relation?: string | null;
}

export interface EditorExtraArtist {
  artist_id: number | null;
  name: string;
  anv?: string | null;
  role: string | null;
  tracks: string | null;
}

export interface EditorLabel {
  name: string;
  catno: string | null;
}

export interface EditorFormat {
  name: string;
  qty: string | null;
  text: string | null;
  descriptions: string[];
}

export interface EditorTrack {
  track_id: number | null; // null = faixa nova, ainda não gravada
  position: string | null;
  type_: string;
  title: string;
  duration: string | null;
  play_count?: number; // só leitura: faixa com execução não pode ser excluída
}

/** Corpo do POST/PUT /api/editor/releases — o álbum inteiro de uma vez. */
export interface EditorReleaseInput {
  title: string;
  year: number | null;
  original_year: number | null;
  country: string | null;
  released: string | null;
  notes: string | null;
  cover_url: string | null;
  artists: EditorArtist[];
  extraartists: EditorExtraArtist[];
  labels: EditorLabel[];
  formats: EditorFormat[];
  genres: string[];
  styles: string[];
  companies: EditorCompany[];
  identifiers: EditorIdentifier[];
  tracks: EditorTrack[];
  copies?: EditorCopy[]; // ausente ao criar álbum novo
}

export interface EditorRelease extends EditorReleaseInput {
  release_id: number;
  manual: boolean; // cadastrado à mão (id negativo), não veio do Discogs
  corrections_count: number; // correções suas neste álbum (dele, das faixas e das cópias)
}

export interface EditorCompany {
  name: string;
  entity_type_name: string | null;
}

export interface EditorIdentifier {
  type: string | null;
  description: string | null;
  value: string;
}

/** Uma cópia física do álbum (não o álbum): pasta, estado, notas, sua nota. */
export interface EditorCopy {
  instance_id: number;
  folder_name: string | null;
  media_condition: string | null;
  sleeve_condition: string | null;
  notes: string | null;
  user_rating: number | null;
}

export interface EditorTrackArtist {
  artist_id: number | null;
  name: string;
  anv?: string | null;
  join_relation?: string | null;
}

export interface EditorTrackCredit {
  artist_id: number | null;
  name: string;
  anv?: string | null;
  role: string | null;
}

/** Corpo do PUT /api/editor/tracks/{id} — a faixa inteira. */
export interface TrackEditInput {
  position: string | null;
  title: string;
  duration: string | null;
  section: string | null;
  work: string | null;
  artists: EditorTrackArtist[];
  credits: EditorTrackCredit[];
}

export interface EditorTrackFull extends TrackEditInput {
  track_id: number;
  release_id: number;
  type_: string;
  play_count: number;
  manual: boolean;
  /** créditos que a ficha mostra mas vêm do álbum ou da obra (só leitura aqui) */
  inherited: { name: string; role: string | null }[];
  album_artist: string | null;
  corrected_fields: string[];
}

export interface EditorOptions {
  formats: string[];
  genres: string[];
  styles: string[];
  roles: string[];
}
