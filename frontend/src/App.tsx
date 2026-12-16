import { useState } from "react";
import { RefreshContext, useRefreshProvider } from "./hooks/useRefresh";
import { TopBar } from "./components/TopBar";
import { BottomNav, type Tab } from "./components/BottomNav";
import { OrientationGuard } from "./components/OrientationGuard";
import { AlbumsScreen } from "./screens/AlbumsScreen";
import { ArtistsScreen } from "./screens/ArtistsScreen";
import { SearchScreen } from "./screens/SearchScreen";
import { StatsScreen } from "./screens/StatsScreen";
import { CollectionScreen } from "./screens/CollectionScreen";
import { AlbumDetailModal } from "./screens/AlbumDetailModal";
import { ArtistDetailModal } from "./screens/ArtistDetailModal";
import { EditorModal } from "./screens/EditorModal";

// tela de edição: fechada (null), aberta na lista ("list") ou direto no
// formulário de um álbum (release_id, vindo do botão Editar do detalhe)
type EditorTarget = null | "list" | number;

function App() {
  const refreshValue = useRefreshProvider();
  const [tab, setTab] = useState<Tab>("albums");
  const [openArtistId, setOpenArtistId] = useState<number | null>(null);
  const [openAlbumId, setOpenAlbumId] = useState<number | null>(null);
  const [editorTarget, setEditorTarget] = useState<EditorTarget>(null);

  return (
    <RefreshContext.Provider value={refreshValue}>
      <OrientationGuard />
      <div className="app-shell">
        <TopBar onOpenEditor={() => setEditorTarget("list")} />
        <main className="app-content">
          {tab === "albums" && <AlbumsScreen onSelectAlbum={setOpenAlbumId} />}
          {tab === "artists" && <ArtistsScreen onSelectArtist={setOpenArtistId} />}
          {tab === "search" && <SearchScreen onSelectAlbum={setOpenAlbumId} />}
          {tab === "stats" && <StatsScreen />}
          {tab === "collection" && <CollectionScreen />}
        </main>
        <BottomNav active={tab} onChange={setTab} />

        {openArtistId !== null && (
          <ArtistDetailModal
            artistId={openArtistId}
            onClose={() => setOpenArtistId(null)}
            onSelectAlbum={setOpenAlbumId}
          />
        )}
        {openAlbumId !== null && (
          <AlbumDetailModal
            releaseId={openAlbumId}
            onClose={() => setOpenAlbumId(null)}
            onEdit={() => setEditorTarget(openAlbumId)}
          />
        )}
        {editorTarget !== null && (
          <EditorModal
            releaseId={editorTarget === "list" ? undefined : editorTarget}
            onClose={() => setEditorTarget(null)}
            onDeleted={(id) => {
              if (id === openAlbumId) setOpenAlbumId(null);
            }}
          />
        )}
      </div>
    </RefreshContext.Provider>
  );
}

export default App;
