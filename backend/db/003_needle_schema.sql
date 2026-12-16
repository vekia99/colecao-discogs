-- Controle da agulha física do toca-discos: modelo, vida útil (em minutos)
-- e data da última troca. Totalmente independente do schema do Discogs e
-- das tabelas de audição (play_events) — só referenciadas por elas via
-- consulta (nunca por FK), então uma reimportação da coleção não toca aqui.
--
-- Cada linha é uma agulha que já foi instalada (histórico completo de
-- trocas, nunca apagado). A agulha atual é a linha com is_current = true —
-- o índice único parcial abaixo garante que só existe uma por vez.

CREATE TABLE IF NOT EXISTS needles (
    id                    SERIAL PRIMARY KEY,
    model                 TEXT,                 -- opcional: "a preencher" no app
    useful_life_minutes   INTEGER NOT NULL,
    replaced_at           DATE NOT NULL,         -- data em que essa agulha entrou em uso
    is_current            BOOLEAN NOT NULL DEFAULT true,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_needles_single_current
    ON needles (is_current) WHERE is_current;
