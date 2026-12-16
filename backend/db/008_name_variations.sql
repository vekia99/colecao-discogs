-- Detalhes de nome que a planilha do usuário (discogs_colecao.py, ver
-- backend/importer/planilha.py) mostra e que ainda não eram guardados nos
-- créditos/artistas de faixa:
--   anv           = "artist name variation": o nome como aparece NESTE disco
--                   (ex.: "Gaya" para o artista "Gaya E Sua Orquestra").
--                   A planilha mostra o anv quando existe, senão o nome.
--   join_relation = palavra que liga um artista ao próximo ("&", "feat.",
--                   "e"...), como já existe em release_artists.
-- Só acrescenta colunas; preenchidas pelo importador a partir do JSON do
-- Discogs (releases.raw_json).

ALTER TABLE extraartists  ADD COLUMN IF NOT EXISTS anv TEXT;
ALTER TABLE track_artists ADD COLUMN IF NOT EXISTS anv TEXT;
ALTER TABLE track_artists ADD COLUMN IF NOT EXISTS join_relation TEXT;
