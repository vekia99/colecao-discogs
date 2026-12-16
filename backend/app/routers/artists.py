"""Artistas presentes na coleção (como artista principal de algum release)."""

from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.deps import get_cursor
from backend.app.utils.duration import seconds_to_hm

router = APIRouter(prefix="/api/artists", tags=["artists"])


@router.get("")
def list_artists(q: str | None = Query(None), limit: int = Query(100, ge=1, le=300), offset: int = Query(0, ge=0)):
    where = "WHERE a.name ILIKE %s" if q else ""
    params = [f"%{q}%"] if q else []
    with get_cursor() as cur:
        cur.execute(
            f"""
            SELECT a.id AS artist_id, a.name,
                   COUNT(DISTINCT ra.release_id) AS album_count,
                   COALESCE(vs.play_count, 0) AS play_count
            FROM artists a
            JOIN release_artists ra ON ra.artist_id = a.id
            LEFT JOIN v_artist_play_stats vs ON vs.artist_id = a.id
            {where}
            GROUP BY a.id, a.name, vs.play_count
            ORDER BY a.name
            LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        )
        rows = cur.fetchall()
    return {"items": rows, "limit": limit, "offset": offset}


@router.get("/{artist_id}")
def artist_detail(artist_id: int):
    with get_cursor() as cur:
        cur.execute("SELECT id AS artist_id, name FROM artists WHERE id = %s", (artist_id,))
        artist = cur.fetchone()
        if not artist:
            return {"artist": None, "albums": []}

        cur.execute(
            """
            SELECT DISTINCT r.id AS release_id, r.title, r.year,
                   (SELECT name FROM formats WHERE release_id = r.id LIMIT 1) AS media_type,
                   COALESCE(rs.play_count, 0) AS play_count,
                   (SELECT uri150 FROM images WHERE release_id = r.id ORDER BY type = 'primary' DESC, id LIMIT 1) AS cover_url
            FROM release_artists ra
            JOIN releases r ON r.id = ra.release_id
            LEFT JOIN v_release_play_stats rs ON rs.release_id = r.id
            WHERE ra.artist_id = %s
            ORDER BY r.year NULLS LAST, r.title
            """,
            (artist_id,),
        )
        albums = cur.fetchall()

        cur.execute("SELECT play_count, seconds_total FROM v_artist_play_stats WHERE artist_id = %s", (artist_id,))
        stats = cur.fetchone() or {"play_count": 0, "seconds_total": 0}

    return {
        "artist": artist,
        "albums": albums,
        "play_stats": {"play_count": stats["play_count"], "duration": seconds_to_hm(stats["seconds_total"])},
    }
