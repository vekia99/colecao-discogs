-- Estatística de audição: execuções registradas, agulha, laser e as views
-- usadas pela API. Nada aqui é tocado pelo importador do Discogs: baixar a
-- coleção de novo nunca apaga histórico.
--
-- Idempotente (IF NOT EXISTS / CREATE OR REPLACE): aplicado a cada subida da
-- API. CREATE OR REPLACE VIEW só aceita coluna nova no FIM da view.

-- Uma linha por faixa ouvida inteira ("✔ Ouvi" no app).
-- ON DELETE RESTRICT: o banco recusa apagar uma faixa ou um álbum que tenha
-- execuções, em vez de apagar o histórico junto.
CREATE TABLE IF NOT EXISTS play_events (
    id                  BIGSERIAL PRIMARY KEY,
    track_id            INTEGER NOT NULL REFERENCES tracks(id) ON DELETE RESTRICT,
    release_id          INTEGER NOT NULL REFERENCES releases(id) ON DELETE RESTRICT,
    collection_item_id  BIGINT REFERENCES collection_items(instance_id) ON DELETE SET NULL,
    -- snapshot no momento da execução: o histórico não muda se o formato ou a
    -- duração forem corrigidos depois.
    media_type          TEXT NOT NULL,            -- 'Vinyl', 'CD', 'Cassette', ...
    duration_seconds    INTEGER,                  -- NULL quando não há duração nem estimativa
    played_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    source              TEXT NOT NULL DEFAULT 'manual',
    -- true quando duration_seconds é estimada (faixa sem duração no Discogs;
    -- ver backend/app/utils/track_duration.py); a UI avisa que o total é estimado.
    duration_estimated  BOOLEAN NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS idx_play_events_track       ON play_events(track_id);
CREATE INDEX IF NOT EXISTS idx_play_events_release     ON play_events(release_id);
CREATE INDEX IF NOT EXISTS idx_play_events_played_at   ON play_events(played_at);
CREATE INDEX IF NOT EXISTS idx_play_events_media_type  ON play_events(media_type);

-- Agulha (vinil) e laser (CD): uma linha por peça já instalada (histórico de
-- trocas, nunca apagado); a atual é a de is_current = true (no máximo uma,
-- pelo índice único parcial). O uso é calculado na consulta, somando as
-- execuções da mídia desde replaced_at, mais prior_usage_seconds (uso antes do
-- cadastro, lançado à mão). Lógica em backend/app/utils/wear_parts.py.
CREATE TABLE IF NOT EXISTS needles (
    id                    SERIAL PRIMARY KEY,
    model                 TEXT,
    useful_life_minutes   INTEGER NOT NULL,
    replaced_at           DATE NOT NULL,         -- data em que entrou em uso
    is_current            BOOLEAN NOT NULL DEFAULT true,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    prior_usage_seconds   INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_needles_single_current
    ON needles (is_current) WHERE is_current;

CREATE TABLE IF NOT EXISTS lasers (
    id                    SERIAL PRIMARY KEY,
    model                 TEXT,
    useful_life_minutes   INTEGER NOT NULL,
    replaced_at           DATE NOT NULL,
    prior_usage_seconds   INTEGER NOT NULL DEFAULT 0,
    is_current            BOOLEAN NOT NULL DEFAULT true,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lasers_single_current
    ON lasers (is_current) WHERE is_current;

-- ---------------------------------------------------------------------------
-- Views usadas pela API (backend/app/routers/stats.py e outros).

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

-- Topbar: agulha = vinil, laser = CD, total = todas as mídias.
CREATE OR REPLACE VIEW v_topbar_stats AS
SELECT
    COALESCE(SUM(duration_seconds) FILTER (WHERE media_type = 'Vinyl'), 0)   AS needle_seconds,
    COUNT(*) FILTER (WHERE media_type = 'Vinyl')                            AS vinyl_tracks_played,
    COUNT(*) FILTER (WHERE media_type = 'CD')                               AS cd_tracks_played,
    COUNT(*)                                                                 AS total_tracks_played,
    COALESCE(SUM(duration_seconds), 0)                                       AS total_seconds,
    COALESCE(SUM(duration_seconds) FILTER (WHERE media_type = 'CD'), 0)      AS laser_seconds
FROM play_events;

-- "Artista mais tocado": cada execução conta para o artista DA FAIXA (numa
-- coletânea, o cantor de cada faixa, e não "Various"). Mesma regra da coluna
-- artista_faixa da planilha (discogs_colecao.py):
--   1. artista(s) principal(is) da própria faixa (track_artists.is_main);
--   2. senão, os da obra/medley (linha "index") à qual a sub-faixa pertence;
--   3. senão, os do álbum (release_artists).
-- Calculado na consulta: corrigir o artista de uma faixa muda o ranking.
CREATE OR REPLACE VIEW v_play_artists AS
SELECT DISTINCT pe.id AS play_id, pe.duration_seconds, pe.played_at, who.artist_id
FROM play_events pe
JOIN tracks t ON t.id = pe.track_id
-- obra (index) da sub-faixa: o index mais próximo acima dela no disco
LEFT JOIN LATERAL (
    SELECT i.id FROM tracks i
     WHERE t.work IS NOT NULL AND i.release_id = t.release_id
       AND i.type_ = 'index' AND i.sort_order < t.sort_order
     ORDER BY i.sort_order DESC LIMIT 1
) idx ON true
CROSS JOIN LATERAL (
    SELECT ta.artist_id FROM track_artists ta
     WHERE ta.track_id = t.id AND ta.is_main AND ta.artist_id IS NOT NULL
    UNION ALL
    SELECT ta.artist_id FROM track_artists ta
     WHERE ta.track_id = idx.id AND ta.is_main AND ta.artist_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM track_artists o
                        WHERE o.track_id = t.id AND o.is_main AND o.artist_id IS NOT NULL)
    UNION ALL
    SELECT ra.artist_id FROM release_artists ra
     WHERE ra.release_id = pe.release_id AND ra.artist_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM track_artists o
                        WHERE o.track_id IN (t.id, idx.id) AND o.is_main AND o.artist_id IS NOT NULL)
) who;

CREATE OR REPLACE VIEW v_artist_play_stats AS
SELECT
    pa.artist_id,
    a.name                                     AS artist_name,
    COUNT(*)                                   AS play_count,
    COALESCE(SUM(pa.duration_seconds), 0)      AS seconds_total,
    MAX(pa.played_at)                          AS last_played_at
FROM v_play_artists pa
JOIN artists a ON a.id = pa.artist_id
GROUP BY pa.artist_id, a.name;
