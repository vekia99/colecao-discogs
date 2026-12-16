import { useState } from "react";
import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { SearchBar } from "../components/SearchBar";
import { AlbumCard } from "../components/AlbumCard";

export function AlbumsScreen({ onSelectAlbum }: { onSelectAlbum: (releaseId: number) => void }) {
  const [q, setQ] = useState("");
  const { data, loading, error } = useFetch(() => api.albums({ q: q || undefined, limit: 120 }), [q]);

  return (
    <div className="screen">
      <SearchBar value={q} onChange={setQ} placeholder="Buscar álbum ou artista..." />
      {loading && <p className="loading-state">Carregando...</p>}
      {error && <p className="error-state">Erro ao carregar álbuns: {error}</p>}
      {data && data.items.length === 0 && <p className="empty-state">Nenhum álbum encontrado.</p>}
      {data && data.items.length > 0 && (
        <div className="screen-list">
          {data.items.map((album) => (
            <AlbumCard key={album.release_id} album={album} onClick={() => onSelectAlbum(album.release_id)} />
          ))}
        </div>
      )}
    </div>
  );
}
