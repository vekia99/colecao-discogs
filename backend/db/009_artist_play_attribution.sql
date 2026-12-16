-- "Artista mais tocado": cada execução conta para o artista DA FAIXA tocada
-- (pedido do usuário — antes contava para o artista do álbum, e coletâneas
-- apareciam como "Various"). Mesma regra da coluna artista_faixa da
-- planilha (discogs_colecao.py):
--   1. artista(s) principal(is) da própria faixa (track_artists.is_main);
--   2. senão, os da obra/medley (linha "index") à qual a sub-faixa pertence;
--   3. senão, os do álbum (release_artists).
-- Calculado na hora da consulta (não é snapshot): uma correção do artista
-- da faixa muda o ranking. Redefine a view de 002_listening_schema.sql — fica
-- aqui porque usa track_artists.is_main, criada em 006.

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
