"""Registro de execuções de faixa ('a agulha tocou essa faixa inteira').

Não há detecção automática de áudio — o usuário confirma manualmente no app
depois de ouvir a faixa inteira, e isso grava 1 play_event. É esse evento que
alimenta a topbar (horas tocadas pela agulha, faixas por mídia) e os rankings
de mais tocado."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.app.deps import get_cursor
from backend.app.utils.duration import duration_to_seconds, seconds_to_hm
from backend.app.utils.track_duration import estimate_avg_duration_seconds

router = APIRouter(prefix="/api/plays", tags=["plays"])


class RegisterPlay(BaseModel):
    track_id: int
    collection_item_id: int | None = None


class RegisterPlays(BaseModel):
    """Várias faixas de uma vez: um lado do LP ou o disco inteiro."""

    track_ids: list[int]
    collection_item_id: int | None = None


def _insert_play(cur, track_id: int, collection_item_id: int | None) -> dict:
    """Grava 1 play_event para a faixa (dentro da transação de quem chama)."""
    cur.execute(
        "SELECT id, release_id, duration, type_ FROM tracks WHERE id = %s",
        (track_id,),
    )
    track = cur.fetchone()
    if not track:
        raise HTTPException(status_code=404, detail=f"Faixa {track_id} não encontrada")
    if track["type_"] != "track":
        # heading/index do tracklist não é faixa tocável
        raise HTTPException(status_code=400, detail=f"Faixa {track_id} não é tocável")

    cur.execute("SELECT name FROM formats WHERE release_id = %s LIMIT 1", (track["release_id"],))
    fmt = cur.fetchone()
    media_type = fmt["name"] if fmt else "Unknown"

    if collection_item_id is not None:
        cur.execute(
            "SELECT 1 FROM collection_items WHERE instance_id = %s AND release_id = %s",
            (collection_item_id, track["release_id"]),
        )
        if not cur.fetchone():
            raise HTTPException(status_code=400, detail="collection_item_id não pertence a esse álbum")

    duration_seconds = duration_to_seconds(track["duration"])
    duration_estimated = False
    if duration_seconds is None:
        # Faixa sem duração cadastrada no Discogs (comum em vinil) — sem
        # isso, o play entraria com duration_seconds NULL e não
        # descontaria nada da vida útil da agulha nem da topbar, mesmo
        # tendo sido ouvida inteira. Mesma estimativa usada na tela do
        # álbum (média das faixas do disco, ou da coleção se o álbum
        # inteiro não tiver nenhuma duração cadastrada).
        duration_seconds = estimate_avg_duration_seconds(cur, track["release_id"])
        duration_estimated = duration_seconds is not None

    cur.execute(
        """
        INSERT INTO play_events (track_id, release_id, collection_item_id, media_type, duration_seconds, duration_estimated)
        VALUES (%s,%s,%s,%s,%s,%s)
        RETURNING id, played_at
        """,
        (track_id, track["release_id"], collection_item_id, media_type, duration_seconds, duration_estimated),
    )
    created = cur.fetchone()
    return {
        "play_id": created["id"],
        "played_at": created["played_at"],
        "media_type": media_type,
        "duration_seconds": duration_seconds,
        "duration_estimated": duration_estimated,
    }


@router.post("")
def register_play(body: RegisterPlay):
    with get_cursor(commit=True) as cur:
        result = _insert_play(cur, body.track_id, body.collection_item_id)
        cur.execute("SELECT play_count, seconds_total FROM v_track_play_stats WHERE track_id = %s", (body.track_id,))
        track_stats = cur.fetchone()

    return {
        **result,
        "track_stats": {
            "play_count": track_stats["play_count"],
            "duration": seconds_to_hm(track_stats["seconds_total"]),
        },
    }


@router.post("/batch")
def register_plays(body: RegisterPlays):
    """Registra várias faixas numa transação só: ou entram todas, ou nenhuma.
    Cada faixa continua sendo um play_event próprio (o histórico por faixa
    e os rankings não mudam)."""
    if not body.track_ids:
        raise HTTPException(status_code=400, detail="Nenhuma faixa informada")
    if len(set(body.track_ids)) != len(body.track_ids):
        raise HTTPException(status_code=400, detail="Faixa repetida na lista")
    with get_cursor(commit=True) as cur:
        plays = [_insert_play(cur, tid, body.collection_item_id) for tid in body.track_ids]
    total = sum(p["duration_seconds"] or 0 for p in plays)
    return {
        "plays": plays,
        "count": len(plays),
        "duration": seconds_to_hm(total),
    }


@router.get("/recent")
def recent_plays(limit: int = Query(30, ge=1, le=200)):
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT pe.id AS play_id, pe.played_at, pe.media_type, pe.duration_seconds,
                   t.id AS track_id, t.title AS track_title, t.position,
                   r.id AS release_id, r.title AS release_title,
                   (SELECT string_agg(name, ' / ' ORDER BY position)
                      FROM release_artists WHERE release_id = r.id) AS artist_names
            FROM play_events pe
            JOIN tracks t ON t.id = pe.track_id
            JOIN releases r ON r.id = pe.release_id
            ORDER BY pe.played_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        rows = cur.fetchall()
    return {"items": rows}


@router.delete("/{play_id}")
def delete_play(play_id: int):
    """Desfaz um registro (ex.: clique errado). Único jeito de 'editar' o
    histórico — os totais são sempre derivados de play_events, nunca guardados
    separadamente, então apagar aqui já corrige a topbar e os rankings."""
    with get_cursor(commit=True) as cur:
        cur.execute("DELETE FROM play_events WHERE id = %s RETURNING id", (play_id,))
        deleted = cur.fetchone()
    if not deleted:
        raise HTTPException(status_code=404, detail="Registro de execução não encontrado")
    return {"deleted": play_id}
