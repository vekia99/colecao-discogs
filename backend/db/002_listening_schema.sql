-- Estatísticas de audição: totalmente independente das tabelas importadas do
-- Discogs (001_discogs_schema.sql). Uma reimportação da coleção (que faz
-- DELETE+INSERT nas tabelas "filhas" de release, como tracks/artists/labels)
-- NUNCA apaga o que está aqui. Idempotente (CREATE TABLE/INDEX IF NOT EXISTS).
--
-- Por que isso é seguro contra reimportação:
--   - `tracks` passou a ser UPSERT por (release_id, sort_order) em vez de
--     DELETE+INSERT (ver import_collection.py) — então tracks.id é estável
--     entre importações, e play_events.track_id continua apontando pra faixa certa.
--   - A FK abaixo usa ON DELETE RESTRICT: se algo tentar apagar uma faixa que
--     já tem execuções registradas, o banco recusa a operação em vez de
--     apagar o histórico silenciosamente.

CREATE TABLE IF NOT EXISTS play_events (
    id                  BIGSERIAL PRIMARY KEY,
    track_id            INTEGER NOT NULL REFERENCES tracks(id) ON DELETE RESTRICT,
    release_id          INTEGER NOT NULL REFERENCES releases(id) ON DELETE RESTRICT,
    collection_item_id  BIGINT REFERENCES collection_items(instance_id) ON DELETE SET NULL,
    -- snapshot no momento da execução: histórico não muda se o dado cadastral
    -- mudar depois (ex.: você corrigir o formato ou a duração no Discogs).
    media_type          TEXT NOT NULL,            -- 'Vinyl', 'CD', 'Cassette', ...
    duration_seconds    INTEGER,                  -- NULL quando o Discogs não informa a duração da faixa
    played_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    source              TEXT NOT NULL DEFAULT 'manual'  -- 'manual' = usuário marcou como ouvida no app
);
CREATE INDEX IF NOT EXISTS idx_play_events_track       ON play_events(track_id);
CREATE INDEX IF NOT EXISTS idx_play_events_release     ON play_events(release_id);
CREATE INDEX IF NOT EXISTS idx_play_events_played_at   ON play_events(played_at);
CREATE INDEX IF NOT EXISTS idx_play_events_media_type  ON play_events(media_type);

-- Views agregadas usadas pela API. CREATE OR REPLACE é seguro de rodar de
-- novo — não mexe em dado nenhum, só redefine a "consulta enlatada".

CREATE OR REPLACE VIEW v_track_play_stats AS
SELECT
    track_id,
    release_id,
    COUNT(*)                                   AS play_count,
    COALESCE(SUM(duration_seconds), 0)         AS seconds_total,
    MAX(played_at)                             AS last_played_at
FROM play_events
GROUP BY track_id, release_id;

CREATE OR REPLACE VIEW v_release_play_stats AS
SELECT
    release_id,
    COUNT(*)                                   AS play_count,
    COALESCE(SUM(duration_seconds), 0)         AS seconds_total,
    MAX(played_at)                             AS last_played_at
FROM play_events
GROUP BY release_id;

-- "Artista mais tocado": esta é a versão original (artista do álbum). Ela é
-- REDEFINIDA em 009_artist_play_attribution.sql (artista da própria faixa),
-- que roda depois a cada startup — é aquela que vale.
CREATE OR REPLACE VIEW v_artist_play_stats AS
SELECT
    ra.artist_id,
    a.name                                     AS artist_name,
    COUNT(*)                                   AS play_count,
    COALESCE(SUM(pe.duration_seconds), 0)      AS seconds_total,
    MAX(pe.played_at)                          AS last_played_at
FROM play_events pe
JOIN release_artists ra ON ra.release_id = pe.release_id
JOIN artists a ON a.id = ra.artist_id
WHERE ra.artist_id IS NOT NULL
GROUP BY ra.artist_id, a.name;

-- Resumo único usado na topbar do app.
CREATE OR REPLACE VIEW v_topbar_stats AS
SELECT
    COALESCE(SUM(duration_seconds) FILTER (WHERE media_type = 'Vinyl'), 0)   AS needle_seconds,
    COUNT(*) FILTER (WHERE media_type = 'Vinyl')                            AS vinyl_tracks_played,
    COUNT(*) FILTER (WHERE media_type = 'CD')                               AS cd_tracks_played,
    COUNT(*)                                                                 AS total_tracks_played,
    COALESCE(SUM(duration_seconds), 0)                                       AS total_seconds,
    -- tempo do laser (CD): coluna no fim porque CREATE OR REPLACE VIEW só
    -- aceita coluna nova depois das existentes
    COALESCE(SUM(duration_seconds) FILTER (WHERE media_type = 'CD'), 0)      AS laser_seconds
FROM play_events;
