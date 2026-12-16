"""Busca de faixas — usado na tela de busca por música."""

from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.deps import get_cursor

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

