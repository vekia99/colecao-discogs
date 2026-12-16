"""Estatísticas agregadas de audição — usadas pela topbar e pela tela de
Estatísticas do app. Fonte: play_events e as views em
backend/db/002_listening_schema.sql."""

from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.deps import get_cursor
from backend.app.utils.duration import duration_to_seconds, seconds_to_hm

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/collection")
def collection_summary():
    """Tamanho da coleção cadastrada (não tem relação com histórico de
    audição): total de álbuns, total de faixas/títulos e a soma da duração
    de todas as faixas com duração cadastrada no Discogs."""
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS total_albums FROM releases")
        total_albums = cur.fetchone()["total_albums"]

        cur.execute("SELECT COUNT(*) AS total_titles FROM tracks WHERE type_ = 'track'")
        total_titles = cur.fetchone()["total_titles"]

        cur.execute(
            "SELECT duration FROM tracks WHERE type_ = 'track' AND duration IS NOT NULL AND duration <> ''"
        )
        durations = [duration_to_seconds(r["duration"]) for r in cur.fetchall()]
        total_seconds = sum(s for s in durations if s is not None)

    return {
        "total_albums": total_albums,
        "total_titles": total_titles,
        "total_duration": seconds_to_hm(total_seconds),
    }


@router.get("/topbar")
def topbar():
    """Resumo fixo mostrado na topbar: horas tocadas pela agulha (só vinil),
    horas do laser (só CD),
    faixas ouvidas por mídia, horas totais ouvidas (todas as mídias)."""
    with get_cursor() as cur:
        cur.execute("SELECT * FROM v_topbar_stats")
        row = cur.fetchone() or {
            "needle_seconds": 0,
            "vinyl_tracks_played": 0,
            "cd_tracks_played": 0,
            "total_tracks_played": 0,
            "total_seconds": 0,
            "laser_seconds": 0,
        }
    return {
        "needle": seconds_to_hm(row["needle_seconds"]),
        "vinyl_tracks_played": row["vinyl_tracks_played"],
        "cd_tracks_played": row["cd_tracks_played"],
        "total_tracks_played": row["total_tracks_played"],
        "total": seconds_to_hm(row["total_seconds"]),
        "laser": seconds_to_hm(row["laser_seconds"]),
    }


@router.get("/top")
def top(
    by: str = Query("album", pattern="^(album|track|artist)$"),
    limit: int = Query(10, ge=1, le=50),
):
    """Ranking do mais tocado: álbum, faixa ou artista."""
    with get_cursor() as cur:
        if by == "album":
            cur.execute(
                """
                SELECT r.id AS release_id, r.title, rs.play_count, rs.seconds_total,
                       (SELECT string_agg(name, ' / ' ORDER BY position)
                          FROM release_artists WHERE release_id = r.id) AS artist_names
                FROM v_release_play_stats rs
                JOIN releases r ON r.id = rs.release_id
                ORDER BY rs.play_count DESC, rs.seconds_total DESC
                LIMIT %s
                """,
                (limit,),
            )
        elif by == "track":
            cur.execute(
                """
                SELECT t.id AS track_id, t.title, t.position, ts.play_count, ts.seconds_total,
                       r.id AS release_id, r.title AS release_title,
                       (SELECT string_agg(name, ' / ' ORDER BY position)
                          FROM release_artists WHERE release_id = r.id) AS artist_names
                FROM v_track_play_stats ts
                JOIN tracks t ON t.id = ts.track_id
                JOIN releases r ON r.id = ts.release_id
                ORDER BY ts.play_count DESC, ts.seconds_total DESC
                LIMIT %s
                """,
                (limit,),
            )
        else:  # artist
            cur.execute(
                """
                SELECT artist_id, artist_name, play_count, seconds_total
                FROM v_artist_play_stats
                ORDER BY play_count DESC, seconds_total DESC
                LIMIT %s
                """,
                (limit,),
            )
        rows = cur.fetchall()

    for r in rows:
        r["duration"] = seconds_to_hm(r.pop("seconds_total"))
    return {"by": by, "items": rows}
