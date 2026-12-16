-- Tabelas com os dados da coleção baixados do Discogs.
--
-- Aplicado a cada subida da API, junto com 002 e 003, em ordem alfabética
-- (backend/common/db.py: apply_schema). Tem de continuar idempotente:
-- CREATE ... IF NOT EXISTS. Coluna nova numa tabela que já existe:
-- ALTER TABLE ... ADD COLUMN IF NOT EXISTS, no fim do arquivo.
--
-- O importador (backend/importer/import_collection.py) regrava estas tabelas
-- a cada atualização, mas nunca troca o id de uma faixa (ver tracks abaixo).
-- Elas guardam sempre o valor EFETIVO: Discogs + correções manuais
-- (003_correcoes.sql). O original do Discogs fica em releases.raw_json.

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

-- Álbum cadastrado à mão pelo app recebe id NEGATIVO (o Discogs só usa
-- positivos): nunca colide, e o importador nunca o sobrescreve nem apaga.
CREATE TABLE IF NOT EXISTS releases (
    id                  INTEGER PRIMARY KEY,          -- release_id do Discogs
    master_id           INTEGER,
    master_url          TEXT,
    title               TEXT NOT NULL,
    year                INTEGER,                      -- ano DESTA prensagem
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
    raw_json            JSONB,                        -- JSON completo da API do Discogs
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    original_year       INTEGER                       -- ano do lançamento original (master)
);
CREATE INDEX IF NOT EXISTS idx_releases_title ON releases(title);
CREATE INDEX IF NOT EXISTS idx_releases_master ON releases(master_id);

-- Uma linha por CÓPIA FÍSICA na coleção (instance_id do Discogs). Um mesmo
-- release_id aparece mais de uma vez quando há mais de uma cópia do álbum.
CREATE TABLE IF NOT EXISTS collection_items (
    instance_id       BIGINT PRIMARY KEY,   -- id único da cópia, dado pelo Discogs
    release_id        INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    folder_id         INTEGER,
    date_added        TIMESTAMPTZ,
    user_rating       INTEGER,
    folder_name       TEXT,                 -- pasta da coleção no Discogs
    media_condition   TEXT,                 -- campos de coleção do Discogs:
    sleeve_condition  TEXT,                 --   "Media Condition", "Sleeve Condition"
    notes             TEXT                  --   e "Notes"
);
CREATE INDEX IF NOT EXISTS idx_collection_items_release ON collection_items(release_id);

CREATE TABLE IF NOT EXISTS release_artists (
    id             SERIAL PRIMARY KEY,
    release_id     INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    artist_id      INTEGER REFERENCES artists(id),
    name           TEXT,
    anv            TEXT,      -- "artist name variation": o nome como aparece NESTE disco
    role           TEXT,
    join_relation  TEXT,      -- "&", "feat.", "with" etc. entre um artista e o próximo
    position       INTEGER
);
CREATE INDEX IF NOT EXISTS idx_release_artists_release ON release_artists(release_id);

-- Créditos do álbum (produção, músicos, design…). `tracks` preenchido = o
-- crédito vale só para essas faixas (ex.: "A1 to A3", "1, 7", "A" = lado A).
CREATE TABLE IF NOT EXISTS extraartists (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    artist_id    INTEGER REFERENCES artists(id),
    name         TEXT,
    role         TEXT,
    tracks       TEXT,
    anv          TEXT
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
    entity_type_name  TEXT   -- ex.: "Pressed By", "Distributed By"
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

-- A primeira mídia (name) define se uma execução conta como vinil (agulha)
-- ou CD (laser).
CREATE TABLE IF NOT EXISTS formats (
    id            SERIAL PRIMARY KEY,
    release_id    INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    name          TEXT,          -- Vinyl, CD, Cassette...
    qty           TEXT,
    text          TEXT,          -- texto livre (ex.: "180g")
    descriptions  TEXT[]         -- ex.: {LP, Album, Reissue}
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

-- Faixas. O id NUNCA muda numa reimportação: o importador casa as faixas do
-- Discogs com as existentes por posição (A1, B2…) e depois por título
-- (match_existing_tracks em import_collection.py) e atualiza a linha, em
-- vez de apagar e recriar. É o que mantém o histórico de audição
-- (play_events, em 002) ligado à faixa certa.
CREATE TABLE IF NOT EXISTS tracks (
    id           SERIAL PRIMARY KEY,
    release_id   INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    position     TEXT,      -- ex.: "A1", "2", "1-04"
    type_        TEXT,      -- track / heading / index (só 'track' é tocável)
    title        TEXT,
    duration     TEXT,
    sort_order   INTEGER,   -- só ordem de exibição; regravada a cada importação
    section      TEXT,      -- título do último "heading" antes da faixa (ex.: "Disco 1")
    work         TEXT,      -- título do "index" (obra/medley) do qual a faixa é parte
    CONSTRAINT tracks_release_sort_uniq UNIQUE (release_id, sort_order)
);
CREATE INDEX IF NOT EXISTS idx_tracks_release ON tracks(release_id);

-- Artistas da faixa: is_main = artista principal (comum em coletâneas);
-- os demais são créditos da faixa ("Producer", "Written-By"...).
CREATE TABLE IF NOT EXISTS track_artists (
    id             SERIAL PRIMARY KEY,
    track_id       INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    artist_id      INTEGER REFERENCES artists(id),
    name           TEXT,
    role           TEXT,
    is_main        BOOLEAN NOT NULL DEFAULT false,
    anv            TEXT,
    join_relation  TEXT
);
CREATE INDEX IF NOT EXISTS idx_track_artists_track ON track_artists(track_id);
