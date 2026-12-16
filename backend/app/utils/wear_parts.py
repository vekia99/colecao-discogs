"""Peças que se desgastam com o uso: a agulha do toca-discos (vinil) e o
laser do CD player (CD). As duas funcionam igual, só muda a tabela e a mídia
contada:

- cada troca é uma linha nova na tabela (histórico nunca apagado); a peça
  atual é a de `is_current = true`;
- "usado" = tempo das execuções (play_events) da mídia desde a data da troca
  + o uso anterior ao cadastro (`prior_usage_seconds`, lançado à mão uma
  vez, pra peça que já vinha sendo usada antes de existir o controle);
- "restante" = vida útil cadastrada − usado (pode ficar negativo: vencida).

Routers: backend/app/routers/needle.py e laser.py."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException
from pydantic import BaseModel, Field

from backend.app.utils.duration import seconds_to_hm


@dataclass(frozen=True)
class WearPart:
    table: str       # nome fixo da tabela (nunca vem do usuário)
    media_type: str  # play_events.media_type que desgasta a peça


NEEDLE = WearPart(table="needles", media_type="Vinyl")
LASER = WearPart(table="lasers", media_type="CD")


class RegisterWearPart(BaseModel):
    model: str | None = None
    useful_life_minutes: int
    replaced_at: date
    prior_usage_seconds: int = Field(default=0, ge=0)


def current_with_usage(cur, part: WearPart) -> dict | None:
    cur.execute(f"SELECT * FROM {part.table} WHERE is_current LIMIT 1")
    row = cur.fetchone()
    if not row:
        return None

    cur.execute(
        """
        SELECT COALESCE(SUM(duration_seconds), 0)          AS seconds_used,
               COALESCE(BOOL_OR(duration_estimated), false) AS used_estimated
        FROM play_events
        WHERE media_type = %s AND played_at::date >= %s
        """,
        (part.media_type, row["replaced_at"]),
    )
    usage = cur.fetchone()
    prior_usage_seconds = row["prior_usage_seconds"]
    seconds_used = usage["seconds_used"] + prior_usage_seconds

    useful_life_seconds = row["useful_life_minutes"] * 60
    remaining_seconds = useful_life_seconds - seconds_used

    # Arredonda pro minuto mais próximo (não trunca pra baixo): recalculado do
    # zero a cada chamada a partir da soma exata em segundos guardada em
    # play_events, então esse arredondamento nunca acumula erro faixa após
    # faixa — é só o último passo de exibição, sempre a partir da mesma fonte.
    remaining_minutes = round(remaining_seconds / 60)

    return {
        "id": row["id"],
        "model": row["model"],
        "useful_life_minutes": row["useful_life_minutes"],
        "replaced_at": row["replaced_at"],
        "prior_usage_seconds": prior_usage_seconds,
        "used": seconds_to_hm(seconds_used),
        "used_estimated": usage["used_estimated"],
        "remaining": seconds_to_hm(max(remaining_seconds, 0)),
        "remaining_minutes": remaining_minutes,  # pode ficar negativo: vida útil vencida
        "expired": remaining_seconds <= 0,
    }


def register(cur, part: WearPart, body: RegisterWearPart) -> dict:
    """Troca nova ou primeiro cadastro: vira a peça atual; a anterior (se
    houver) fica no histórico."""
    if body.useful_life_minutes <= 0:
        raise HTTPException(status_code=422, detail="Vida útil precisa ser maior que zero")
    cur.execute(f"UPDATE {part.table} SET is_current = false WHERE is_current")
    cur.execute(
        f"""
        INSERT INTO {part.table} (model, useful_life_minutes, replaced_at, prior_usage_seconds, is_current)
        VALUES (%s, %s, %s, %s, true)
        """,
        (body.model, body.useful_life_minutes, body.replaced_at, body.prior_usage_seconds),
    )
    return current_with_usage(cur, part)
