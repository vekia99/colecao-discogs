-- Detalhes da coleção que o importador passou a trazer do Discogs, pra o
-- banco ficar tão completo quanto o export em CSV da coleção
-- (ver CLAUDE.md, seção "Correções manuais"). Só acrescenta colunas; nenhum dado existente muda.

-- Ano do lançamento original (ano do "master" no Discogs) — `year` é o ano
-- desta prensagem específica, que pode ser uma reedição bem posterior.
ALTER TABLE releases ADD COLUMN IF NOT EXISTS original_year INTEGER;

-- Dados da CÓPIA física (não do álbum): pasta da coleção no Discogs e os
-- campos de coleção "Media Condition", "Sleeve Condition" e "Notes".
ALTER TABLE collection_items ADD COLUMN IF NOT EXISTS folder_name      TEXT;
ALTER TABLE collection_items ADD COLUMN IF NOT EXISTS media_condition  TEXT;
ALTER TABLE collection_items ADD COLUMN IF NOT EXISTS sleeve_condition TEXT;
ALTER TABLE collection_items ADD COLUMN IF NOT EXISTS notes            TEXT;

-- Agrupamentos do tracklist, repetidos em cada faixa pra facilitar consulta:
--   section = título do último "heading" antes da faixa (ex.: "Disco 1")
--   work    = título do "index" ao qual a faixa pertence (ex.: a sinfonia
--             da qual a faixa é um movimento). As sub-faixas de um index
--             viram faixas próprias (type_ = 'track'); a linha do index
--             continua existindo como cabeçalho (type_ = 'index').
ALTER TABLE tracks ADD COLUMN IF NOT EXISTS section TEXT;
ALTER TABLE tracks ADD COLUMN IF NOT EXISTS work    TEXT;

-- track_artists guardava só créditos da faixa (extraartists: "Producer",
-- "Written-By"...). is_main = true marca o artista principal da faixa
-- (campo `artists` da faixa no Discogs — comum em coletâneas, onde cada
-- faixa é de um artista diferente do artista do álbum).
ALTER TABLE track_artists ADD COLUMN IF NOT EXISTS is_main BOOLEAN NOT NULL DEFAULT false;
