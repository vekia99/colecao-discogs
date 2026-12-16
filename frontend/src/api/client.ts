// Cliente HTTP fino pra API. Em produção o front é servido pelo mesmo
// serviço FastAPI (ver backend/app/main.py), então BASE_URL fica vazio e as
// chamadas são relativas (/api/...). Em dev, o Vite faz proxy de /api pro
// backend local (ver server.proxy em vite.config.ts), então BASE_URL
// continua vazio nos dois casos — só é preciso setar VITE_API_URL num caso
// raro de API rodando em outro endereço (ver frontend/.env.example).
import type {
  AlbumDetail,
  AlbumListItem,
  ArtistDetail,
  ArtistListItem,
  CollectionSummary,
  EditorOptions,
  EditorRelease,
  EditorReleaseInput,
  EditorTrackFull,
  TrackEditInput,
  PlayEvent,
  RefreshCollectionStatus,
  RegisterWearPartInput,
  RegisterPlayResponse,
  RegisterPlaysResponse,
  TopbarStats,
  TopItem,
  TrackSearchItem,
  WearPartInfo,
} from "./types";

const BASE_URL = import.meta.env.VITE_API_URL ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${body}`);
  }
  return res.json() as Promise<T>;
}

/** Mensagem legível de um erro da API: request() lança "409 Conflict: {json}";
 * quando o corpo é o {"detail": "..."} do FastAPI, devolve só o texto. */
export function errorMessage(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  const json = raw.slice(raw.indexOf("{"));
  try {
    const detail = JSON.parse(json).detail;
    if (typeof detail === "string") return detail;
  } catch {
    // corpo não é JSON — cai no texto bruto
  }
  return raw;
}

function qs(params: Record<string, string | number | undefined | null>): string {
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") usp.set(k, String(v));
  }
  const s = usp.toString();
  return s ? `?${s}` : "";
}

export const api = {
  topbar: () => request<TopbarStats>("/api/stats/topbar"),
  collectionSummary: () => request<CollectionSummary>("/api/stats/collection"),

  needle: () => request<WearPartInfo | null>("/api/needle"),
  registerNeedle: (body: RegisterWearPartInput) =>
    request<WearPartInfo>("/api/needle", { method: "POST", body: JSON.stringify(body) }),
  laser: () => request<WearPartInfo | null>("/api/laser"),
  registerLaser: (body: RegisterWearPartInput) =>
    request<WearPartInfo>("/api/laser", { method: "POST", body: JSON.stringify(body) }),
  top: (by: "album" | "track" | "artist", limit = 10) =>
    request<{ by: string; items: TopItem[] }>(`/api/stats/top${qs({ by, limit })}`),

  albums: (params: { q?: string; artist_id?: number; media?: string; limit?: number; offset?: number } = {}) =>
    request<{ items: AlbumListItem[] }>(`/api/albums${qs(params)}`),
  albumDetail: (releaseId: number) => request<AlbumDetail>(`/api/albums/${releaseId}`),

  artists: (params: { q?: string; limit?: number } = {}) =>
    request<{ items: ArtistListItem[] }>(`/api/artists${qs(params)}`),
  artistDetail: (artistId: number) => request<ArtistDetail>(`/api/artists/${artistId}`),

  searchTracks: (q: string) => request<{ items: TrackSearchItem[] }>(`/api/tracks${qs({ q })}`),

  registerPlay: (trackId: number, collectionItemId?: number) =>
    request<RegisterPlayResponse>("/api/plays", {
      method: "POST",
      body: JSON.stringify({ track_id: trackId, collection_item_id: collectionItemId ?? null }),
    }),
  /** várias faixas numa transação só (um lado do LP ou o disco inteiro) */
  registerPlays: (trackIds: number[], collectionItemId?: number) =>
    request<RegisterPlaysResponse>("/api/plays/batch", {
      method: "POST",
      body: JSON.stringify({ track_ids: trackIds, collection_item_id: collectionItemId ?? null }),
    }),
  undoPlay: (playId: number) => request<{ deleted: number }>(`/api/plays/${playId}`, { method: "DELETE" }),
  recentPlays: (limit = 30) => request<{ items: PlayEvent[] }>(`/api/plays/recent${qs({ limit })}`),

  refreshCollectionStatus: () => request<RefreshCollectionStatus>("/api/admin/refresh-collection/status"),
  refreshCollection: () => request<{ status: string }>("/api/admin/refresh-collection", { method: "POST" }),

  editorOptions: () => request<EditorOptions>("/api/editor/options"),
  editorRelease: (releaseId: number) => request<EditorRelease>(`/api/editor/releases/${releaseId}`),
  restoreRelease: (releaseId: number) =>
    request<{ release_id: number; removed: number }>(`/api/editor/releases/${releaseId}/restore`, { method: "POST" }),
  editorTrack: (trackId: number) => request<EditorTrackFull>(`/api/editor/tracks/${trackId}`),
  updateTrack: (trackId: number, body: TrackEditInput) =>
    request<{ track_id: number }>(`/api/editor/tracks/${trackId}`, { method: "PUT", body: JSON.stringify(body) }),
  restoreTrack: (trackId: number) =>
    request<{ track_id: number }>(`/api/editor/tracks/${trackId}/restore`, { method: "POST" }),
  createRelease: (body: EditorReleaseInput) =>
    request<{ release_id: number }>("/api/editor/releases", { method: "POST", body: JSON.stringify(body) }),
  updateRelease: (releaseId: number, body: EditorReleaseInput) =>
    request<{ release_id: number }>(`/api/editor/releases/${releaseId}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteRelease: (releaseId: number) =>
    request<{ deleted: number }>(`/api/editor/releases/${releaseId}`, { method: "DELETE" }),
};
