-- Correções manuais sobre os dados do Discogs (ano que faltava, gênero,
-- título de faixa, créditos, estado da cópia...), feitas pelo app ou pela
-- planilha. Como play_events, é uma tabela que o importador NUNCA apaga: ele
-- a reaplica por cima dos dados do Discogs a cada importação, então baixar a
-- coleção de novo (`--refresh`) não desfaz nenhuma correção.
--
-- As tabelas de 001 guardam o valor EFETIVO (Discogs + correção); o original
-- do Discogs continua em releases.raw_json. Leitura, escrita e aplicação:
-- backend/common/corrections.py.
--
-- Sem FK de propósito: entity_id aponta para tabelas diferentes conforme
-- entity, e a correção deve sobreviver mesmo se o registro sumir
-- temporariamente do Discogs.

CREATE TABLE IF NOT EXISTS corrections (
    entity      TEXT   NOT NULL CHECK (entity IN ('release', 'track', 'copy')),
    entity_id   BIGINT NOT NULL,   -- releases.id | tracks.id | collection_items.instance_id
    field       TEXT   NOT NULL,   -- ex.: 'year', 'styles', 'title' (ver corrections.py)
    value       JSONB,             -- valor corrigido; JSON null = "deixar em branco"
    source      TEXT   NOT NULL DEFAULT 'editor',  -- 'editor' (app) | 'csv' (planilha)
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (entity, entity_id, field)
);
