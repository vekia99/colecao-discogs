-- Correções manuais do usuário sobre os dados do Discogs (ano que faltava,
-- gênero/estilo, título de faixa com erro, notas da cópia...). Mesma ideia
-- de play_events: tabela própria, que o importador NUNCA apaga — e que ele
-- reaplica por cima dos dados do Discogs a cada importação. Assim baixar a
-- coleção de novo (`--refresh`) não desfaz o que o usuário corrigiu.
--
-- As tabelas do Discogs (001) guardam sempre o valor EFETIVO (Discogs +
-- correções), então a API e o app não precisam saber que correções
-- existem. O valor original do Discogs continua em releases.raw_json.
-- Lógica de leitura/escrita/aplicação: backend/common/corrections.py.
--
-- Sem FK de propósito: `entity_id` aponta pra tabelas diferentes conforme
-- `entity`, e a correção deve sobreviver mesmo se o registro sumir
-- temporariamente do Discogs.

CREATE TABLE IF NOT EXISTS corrections (
    entity      TEXT   NOT NULL CHECK (entity IN ('release', 'track', 'copy')),
    entity_id   BIGINT NOT NULL,   -- releases.id | tracks.id | collection_items.instance_id
    field       TEXT   NOT NULL,   -- ex.: 'year', 'styles', 'title' (ver corrections.py)
    value       JSONB,             -- valor corrigido; JSON null = "deixar em branco"
    source      TEXT   NOT NULL DEFAULT 'editor',  -- 'editor' (tela do app) | 'csv' (planilha)
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (entity, entity_id, field)
);
