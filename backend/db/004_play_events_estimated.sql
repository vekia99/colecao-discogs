-- Marca quando duration_seconds de um play_event não veio do Discogs, e sim
-- de uma estimativa (faixa sem duração cadastrada — ver
-- backend/app/utils/track_duration.py). Não muda o valor gravado nem o
-- cálculo de nenhuma estatística, só permite a UI avisar "esse total inclui
-- duração estimada" em vez de fingir precisão que não existe.

ALTER TABLE play_events ADD COLUMN IF NOT EXISTS duration_estimated BOOLEAN NOT NULL DEFAULT false;
