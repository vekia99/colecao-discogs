import { useState } from "react";
import { api } from "../api/client";
import { useFetch } from "../hooks/useFetch";
import { useRefresh } from "../hooks/useRefresh";
import { SearchBar } from "../components/SearchBar";
import { TrackRow } from "../components/TrackRow";

/** Busca direta por faixa/música — complementa Álbuns e Artistas, cobrindo
 * o terceiro jeito de "escolher" pedido no CLAUDE.md ("por artista, album
 * e música"). Tocar no texto da linha abre o álbum; o botão ▶ registra a
 * execução sem sair da busca. */
export function SearchScreen({ onSelectAlbum }: { onSelectAlbum: (releaseId: number) => void }) {
  const [q, setQ] = useState("");
  const { bump } = useRefresh();
  const query = q.trim();
  const { data, loading, error } = useFetch(
    () => (query.length >= 2 ? api.searchTracks(query) : Promise.resolve({ items: [] })),
    [query],
  );

  return (
    <div className="screen">
      <SearchBar value={q} onChange={setQ} placeholder="Buscar faixa/música..." />
      {query.length < 2 && <p className="empty-state">Digite ao menos 2 letras para buscar uma faixa.</p>}
      {loading && query.length >= 2 && <p className="loading-state">Carregando...</p>}
      {error && <p className="error-state">Erro na busca: {error}</p>}
      {data && query.length >= 2 && data.items.length === 0 && <p className="empty-state">Nenhuma faixa encontrada.</p>}
      {data && data.items.length > 0 && (
        <ul>
          {data.items.map((t) => (
            <TrackRow
              key={t.track_id}
              position={t.position}
              title={t.title}
              subtitle={`${t.artist_names ?? "?"} — ${t.release_title}`}
              duration={t.duration}
              playCount={t.play_count}
              playable={true}
              onClickRow={() => onSelectAlbum(t.release_id)}
              onRegisterPlay={async () => {
                await api.registerPlay(t.track_id);
                bump();
              }}
            />
          ))}
        </ul>
      )}
    </div>
  );
}
