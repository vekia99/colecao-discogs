import { useState } from "react";
import type { AlbumListItem } from "../api/types";
import { MediaBadge } from "./MediaBadge";
import "./AlbumCard.css";

/** Uma linha de álbum: capa em miniatura, mídia (Vinil/CD), título do álbum
 * e artista. Miniatura vem de images.uri150 (thumbnail já pequeno gerado
 * pelo próprio Discogs) — nesse tamanho (48px) o corte de bordas de uma capa
 * não-quadrada é imperceptível, então usamos object-fit: cover em vez de
 * tentar encaixar a imagem inteira. Sem capa (ou se a imagem falhar ao
 * carregar), cai num placeholder neutro em vez de deixar buraco/erro visível. */
export function AlbumCard({ album, onClick }: { album: AlbumListItem; onClick: () => void }) {
  const [imgFailed, setImgFailed] = useState(false);
  const showCover = album.cover_url && !imgFailed;

  return (
    <button className="album-row" onClick={onClick}>
      {showCover ? (
        <img
          className="album-row-cover"
          src={album.cover_url!}
          alt=""
          loading="lazy"
          onError={() => setImgFailed(true)}
        />
      ) : (
        <div className="album-row-cover album-row-cover-placeholder" aria-hidden="true">
          ♪
        </div>
      )}
      <MediaBadge media={album.media_type} className="album-row-badge" />
      <div className="album-row-text">
        <div className="album-row-title">{album.title}</div>
        <div className="album-row-artist">{album.artist_names ?? "Artista desconhecido"}</div>
      </div>
      {album.play_count > 0 && <div className="album-row-plays">▶ {album.play_count}</div>}
    </button>
  );
}
