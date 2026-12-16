-- Controle do laser do CD player: o mesmo modelo da agulha (003 + 005),
-- mas contando as execuções de mídia 'CD' em vez de 'Vinyl'. Modelo, vida
-- útil (minutos), data da troca e uso anterior ao cadastro (segundos,
-- lançado à mão uma vez). Lógica em backend/app/utils/wear_parts.py.
--
-- Cada linha é um laser que já foi instalado (histórico de trocas, nunca
-- apagado); o atual é o de is_current = true (no máximo um, pelo índice).
-- Sem FK para play_events: a reimportação do Discogs não toca aqui.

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
