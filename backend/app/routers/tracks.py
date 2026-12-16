"""Busca e detalhe de faixas — usado na tela de busca por música."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.app.deps import get_cursor
from backend.app.utils.duration import duration_to_seconds, seconds_to_hm

router = APIRouter(prefix="/api/tracks", tags=["tracks"])


@router.get("")
def search_tracks(q: str = Query(..., min_length=1), limit: int = Query(50, ge=1, le=200)):
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT t.id AS track_id, t.position, t.title, t.duration,
                   r.id AS release_id, r.title AS release_title,
                   (SELECT string_agg(name, ' / ' ORDER BY position)
                      FROM release_artists WHERE release_id = r.id) AS artist_names,
                   (SELECT name FROM formats WHERE release_id = r.id LIMIT 1) AS media_type,
                   COALESCE(ts.play_count, 0) AS play_count
            FROM tracks t
            JOIN releases r ON r.id = t.release_id
            LEFT JOIN v_track_play_stats ts ON ts.track_id = t.id
            WHERE t.type_ = 'track' AND t.title ILIKE %s
            ORDER BY t.title
            LIMIT %s
            """,
            (f"%{q}%", limit),
        )
        rows = cur.fetchall()
    return {"items": rows}


@router.get("/{track_id}")
def track_detail(track_id: int):
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT t.id AS track_id, t.position, t.title, t.duration, t.type_,
                   r.id AS release_id, r.title AS release_title,
                   (SELECT name FROM formats WHERE release_id = r.id LIMIT 1) AS media_type
            FROM tracks t
            JOIN releases r ON r.id = t.release_id
            WHERE t.id = %s
            """,
            (track_id,),
        )
        track = cur.fetchone()
        if not track:
            raise HTTPException(status_code=404, detail="Faixa não encontrada")

        cur.execute("SELECT name, role FROM track_artists WHERE track_id = %s", (track_id,))
        credits = cur.fetchall()

        cur.execute("SELECT play_count, seconds_total, last_played_at FROM v_track_play_stats WHERE track_id = %s", (track_id,))
        stats = cur.fetchone() or {"play_count": 0, "seconds_total": 0, "last_played_at": None}

        cur.execute(
            "SELECT instance_id FROM collection_items WHERE release_id = %s ORDER BY date_added LIMIT 1",
            (track["release_id"],),
        )
        copy = cur.fetchone()

    track["duration_seconds"] = duration_to_seconds(track["duration"])
    return {
        "track": track,
        "credits": credits,
        "default_collection_item_id": copy["instance_id"] if copy else None,
        "play_stats": {
            "play_count": stats["play_count"],
            "duration": seconds_to_hm(stats["seconds_total"]),
            "last_played_at": stats["last_played_at"],
        },
    }
