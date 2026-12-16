import { useState } from "react";
import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { SearchBar } from "../components/SearchBar";
import "./ArtistsScreen.css";

export function ArtistsScreen({ onSelectArtist }: { onSelectArtist: (artistId: number) => void }) {
  const [q, setQ] = useState("");
  const { data, loading, error } = useFetch(() => api.artists({ q: q || undefined, limit: 200 }), [q]);

  return (
    <div className="screen">
      <SearchBar value={q} onChange={setQ} placeholder="Buscar artista..." />
      {loading && <p className="loading-state">Carregando...</p>}
      {error && <p className="error-state">Erro ao carregar artistas: {error}</p>}
      {data && data.items.length === 0 && <p className="empty-state">Nenhum artista encontrado.</p>}
      {data && data.items.length > 0 && (
        <ul className="artist-list">
          {data.items.map((a) => (
            <li key={a.artist_id}>
              <button className="artist-row" onClick={() => onSelectArtist(a.artist_id)}>
                <span className="artist-row-name">{a.name}</span>
                <span className="artist-row-meta">
                  {a.album_count} {a.album_count === 1 ? "álbum" : "álbuns"}
                  {a.play_count > 0 && ` · ▶ ${a.play_count}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
