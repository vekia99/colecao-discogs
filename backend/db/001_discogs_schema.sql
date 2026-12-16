-- Schema para armazenar a coleção pessoal do Discogs localmente.
-- Idempotente: pode ser executado várias vezes (CREATE TABLE IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS artists (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    resource_url  TEXT
);

CREATE TABLE IF NOT EXISTS labels (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    resource_url  TEXT
);

CREATE TABLE IF NOT EXISTS releases (
    id                  INTEGER PRIMARY KEY,          -- release_id do Discogs
    master_id           INTEGER,
    master_url          TEXT,
    title               TEXT NOT NULL,
    year                INTEGER,
    country             TEXT,
    released            TEXT,
    released_formatted  TEXT,
    notes               TEXT,
    data_quality        TEXT,
    status              TEXT,
    discogs_uri         TEXT,
    resource_url        TEXT,
    community_have      INTEGER,
    community_want      INTEGER,
    rating_average      NUMERIC,
    rating_count        INTEGER,
    -- guarda o JSON completo devolvido pela API como rede de segurança
    raw_json            JSONB,
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Uma linha por CÓPIA FÍSICA na coleção (instance_id do Discogs). Um mesmo
-- release_id pode aparecer aqui mais de uma vez quando você tem mais de uma
-- cópia do mesmo álbum cadastrada.
CREATE TABLE IF NOT EXISTS collection_items (
    instance_id   BIGINT PRIMARY KEY,   -- id único da cópia, dado pelo Discogs
    release_id    INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    folder_id     INTEGER,
    date_added    TIMESTAMPTZ,
    user_rating   INTEGER
);
CREATE INDEX IF NOT EXISTS idx_collection_items_release ON collection_items(release_id);

CREATE TABLE IF NOT EXISTS release_artists (
    id             SERIAL PRIMARY KEY,
    release_id     INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    artist_id      INTEGER REFERENCES artists(id),
    name           TEXT,
    anv            TEXT,      -- "artist name variation" usada nesse release
    role           TEXT,
    join_relation  TEXT,      -- "&", "feat.", "with" etc entre artistas
    position       INTEGER
);
CREATE INDEX IF NOT EXISTS idx_release_artists_release ON release_artists(release_id);

CREATE TABLE IF NOT EXISTS extraartists (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    artist_id    INTEGER REFERENCES artists(id),
    name         TEXT,
    role         TEXT,     -- produtor, design, engenharia, etc.
    tracks       TEXT      -- a quais faixas o crédito se aplica (ex: "A1 to A3")
);
CREATE INDEX IF NOT EXISTS idx_extraartists_release ON extraartists(release_id);

CREATE TABLE IF NOT EXISTS release_labels (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    label_id     INTEGER REFERENCES labels(id),
    name         TEXT,
    catno        TEXT
);
CREATE INDEX IF NOT EXISTS idx_release_labels_release ON release_labels(release_id);

CREATE TABLE IF NOT EXISTS companies (
    id                SERIAL PRIMARY KEY,
    release_id        INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    name              TEXT,
    catno             TEXT,
    entity_type       TEXT,
    entity_type_name  TEXT   -- ex: "Pressed By", "Distributed By"
);
CREATE INDEX IF NOT EXISTS idx_companies_release ON companies(release_id);

CREATE TABLE IF NOT EXISTS genres (
    release_id  INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    genre       TEXT NOT NULL,
    PRIMARY KEY (release_id, genre)
);

CREATE TABLE IF NOT EXISTS styles (
    release_id  INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    style       TEXT NOT NULL,
    PRIMARY KEY (release_id, style)
);

CREATE TABLE IF NOT EXISTS formats (
    id            SERIAL PRIMARY KEY,
    release_id    INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    name          TEXT,          -- Vinyl, CD, Cassette...
    qty           TEXT,
    text          TEXT,          -- texto livre (ex: "180g")
    descriptions  TEXT[]         -- ex: {LP, Album, Reissue}
);
CREATE INDEX IF NOT EXISTS idx_formats_release ON formats(release_id);

CREATE TABLE IF NOT EXISTS identifiers (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    type         TEXT,      -- Barcode, Matrix / Runout, etc.
    value        TEXT,
    description  TEXT
);
CREATE INDEX IF NOT EXISTS idx_identifiers_release ON identifiers(release_id);

CREATE TABLE IF NOT EXISTS images (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    type         TEXT,      -- primary / secondary
    uri          TEXT,
    uri150       TEXT,
    width        INTEGER,
    height       INTEGER
);
CREATE INDEX IF NOT EXISTS idx_images_release ON images(release_id);

CREATE TABLE IF NOT EXISTS tracks (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    position     TEXT,      -- ex: "A1", "2", "1-04"
    type_        TEXT,      -- track / heading / index
    title        TEXT,
    duration     TEXT,
    sort_order   INTEGER    -- ordem original no tracklist
);
CREATE INDEX IF NOT EXISTS idx_tracks_release ON tracks(release_id);

-- sort_order = ordem de exibição da faixa no álbum (única por release).
-- O importador NÃO usa essa ordem pra reconhecer a faixa numa reimportação:
-- casa por posição/título (match_existing_tracks em
-- backend/importer/import_collection.py) e atualiza a linha existente em vez
-- de apagar e recriar — assim `tracks.id` não muda, e o histórico de audição
-- em play_events (002_listening_schema.sql) nunca é perdido.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'tracks_release_sort_uniq'
    ) THEN
        ALTER TABLE tracks ADD CONSTRAINT tracks_release_sort_uniq UNIQUE (release_id, sort_order);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS track_artists (
    id          SERIAL PRIMARY KEY,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    artist_id   INTEGER REFERENCES artists(id),
    name        TEXT,
    role        TEXT
);
CREATE INDEX IF NOT EXISTS idx_track_artists_track ON track_artists(track_id);

CREATE INDEX IF NOT EXISTS idx_releases_title ON releases(title);
CREATE INDEX IF NOT EXISTS idx_releases_master ON releases(master_id);
