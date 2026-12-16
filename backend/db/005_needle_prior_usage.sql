-- Uso anterior ao cadastro: quando uma agulha já vinha sendo usada antes de
-- existir esse controle no app, esse valor (lançado manualmente, uma vez,
-- em segundos) é somado ao uso calculado a partir de play_events na hora de
-- descontar da vida útil restante — ver backend/app/routers/needle.py.

ALTER TABLE needles ADD COLUMN IF NOT EXISTS prior_usage_seconds INTEGER NOT NULL DEFAULT 0;
