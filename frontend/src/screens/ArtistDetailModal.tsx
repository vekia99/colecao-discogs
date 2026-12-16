import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { Modal } from "../components/Modal";
import { AlbumCard } from "../components/AlbumCard";

export function ArtistDetailModal({
  artistId,
  onClose,
  onSelectAlbum,
}: {
  artistId: number;
  onClose: () => void;
  onSelectAlbum: (releaseId: number) => void;
}) {
  const { data, loading, error } = useFetch(() => api.artistDetail(artistId), [artistId]);

  return (
    <Modal title={data?.artist?.name ?? "Artista"} onClose={onClose}>
      {loading && <p className="loading-state">Carregando...</p>}
      {error && <p className="error-state">Erro ao carregar artista: {error}</p>}
      {data && (
        <>
          {data.play_stats.play_count > 0 && (
            <p className="album-detail-plays">
              ▶ {data.play_stats.play_count} execuções · {data.play_stats.duration.hours}h
              {String(data.play_stats.duration.minutes).padStart(2, "0")}
            </p>
          )}
          <h3 className="section-title">Álbuns na coleção</h3>
          <div className="screen-list">
            {data.albums.map((album) => (
              <AlbumCard key={album.release_id} album={album} onClick={() => onSelectAlbum(album.release_id)} />
            ))}
          </div>
        </>
      )}
    </Modal>
  );
}
