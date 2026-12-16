"""Álbuns (releases) da coleção: listagem/busca e detalhe completo (artistas,
participantes, faixas e estatísticas de audição)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.app.deps import get_cursor
from backend.app.utils.duration import duration_to_seconds, seconds_to_duration_text, seconds_to_hm
from backend.app.utils.credits import attach_track_credits
from backend.app.utils.track_duration import estimate_avg_duration_seconds

router = APIRouter(prefix="/api/albums", tags=["albums"])


@router.get("")
def list_albums(
    q: str | None = Query(None, description="Busca por título do álbum ou nome do artista"),
    artist_id: int | None = None,
    media: str | None = Query(None, pattern="^(Vinyl|CD)$"),
    limit: int = Query(60, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    where = []
    params: list = []

    if q:
        where.append(
            "(r.title ILIKE %s OR EXISTS ("
            "  SELECT 1 FROM release_artists ra2 WHERE ra2.release_id = r.id AND ra2.name ILIKE %s))"
        )
        params += [f"%{q}%", f"%{q}%"]
    if artist_id:
        where.append("EXISTS (SELECT 1 FROM release_artists ra3 WHERE ra3.release_id = r.id AND ra3.artist_id = %s)")
        params.append(artist_id)
    if media:
        where.append("EXISTS (SELECT 1 FROM formats f2 WHERE f2.release_id = r.id AND f2.name = %s)")
        params.append(media)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""

    with get_cursor() as cur:
        cur.execute(
            f"""
            SELECT r.id AS release_id, r.title, r.year,
                   (SELECT string_agg(name, ' / ' ORDER BY position)
                      FROM release_artists WHERE release_id = r.id) AS artist_names,
                   (SELECT name FROM formats WHERE release_id = r.id LIMIT 1) AS media_type,
                   (SELECT COUNT(*) FROM collection_items WHERE release_id = r.id) AS copies,
                   COALESCE((SELECT play_count FROM v_release_play_stats WHERE release_id = r.id), 0) AS play_count,
                   (SELECT uri150 FROM images WHERE release_id = r.id ORDER BY type = 'primary' DESC, id LIMIT 1) AS cover_url
            FROM releases r
            {where_sql}
            ORDER BY r.title
            LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        )
        rows = cur.fetchall()
    return {"items": rows, "limit": limit, "offset": offset}


@router.get("/{release_id}")
def album_detail(release_id: int):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM releases WHERE id = %s", (release_id,))
        release = cur.fetchone()
        if not release:
            raise HTTPException(status_code=404, detail="Álbum não encontrado")
        release.pop("raw_json", None)  # payload bruto do Discogs, não precisa ir pra API

        cur.execute(
            """SELECT artist_id, name, anv, role, join_relation, position
                 FROM release_artists WHERE release_id = %s ORDER BY position""",
            (release_id,),
        )
        main_artists = cur.fetchall()

        cur.execute(
            """SELECT artist_id, name, anv, role, tracks
                 FROM extraartists WHERE release_id = %s ORDER BY id""",
            (release_id,),
        )
        participants = cur.fetchall()

        cur.execute(
            """SELECT rl.name, rl.catno FROM release_labels rl WHERE release_id = %s""",
            (release_id,),
        )
        labels = cur.fetchall()

        cur.execute(
            """SELECT name, qty, text, descriptions FROM formats WHERE release_id = %s""",
            (release_id,),
        )
        formats = cur.fetchall()
        media_type = formats[0]["name"] if formats else None

        cur.execute(
            """SELECT genre FROM genres WHERE release_id = %s""",
            (release_id,),
        )
        genres = [r["genre"] for r in cur.fetchall()]

        cur.execute(
            """SELECT style FROM styles WHERE release_id = %s""",
            (release_id,),
        )
        styles = [r["style"] for r in cur.fetchall()]

        cur.execute(
            """SELECT instance_id, folder_id, folder_name, date_added, user_rating,
                      media_condition, sleeve_condition, notes
                 FROM collection_items WHERE release_id = %s ORDER BY date_added""",
            (release_id,),
        )
        copies = cur.fetchall()

        cur.execute(
            """
            SELECT t.id AS track_id, t.position, t.type_, t.title, t.duration, t.sort_order,
                   t.section, t.work,
                   COALESCE(ts.play_count, 0) AS play_count,
                   COALESCE(ts.seconds_total, 0) AS seconds_total,
                   ts.last_played_at,
                   (SELECT json_agg(json_build_object('name', ta.name, 'anv', ta.anv, 'role', ta.role) ORDER BY ta.id)
                      FROM track_artists ta WHERE ta.track_id = t.id AND NOT ta.is_main) AS credits,
                   (SELECT string_agg(ta.name, ', ' ORDER BY ta.id)
                      FROM track_artists ta WHERE ta.track_id = t.id AND ta.is_main) AS track_artists
            FROM tracks t
            LEFT JOIN v_track_play_stats ts ON ts.track_id = t.id
            WHERE t.release_id = %s
            ORDER BY t.sort_order
            """,
            (release_id,),
        )
        tracks = cur.fetchall()
        # ficha de cada faixa = da obra + própria + do álbum que indica a faixa
        # (mesma regra da planilha; ver utils/credits.py)
        attach_track_credits(tracks, participants)

        cur.execute("SELECT play_count, seconds_total FROM v_release_play_stats WHERE release_id = %s", (release_id,))
        release_stats = cur.fetchone() or {"play_count": 0, "seconds_total": 0}

        for t in tracks:
            t["duration_seconds"] = duration_to_seconds(t["duration"])
            t["play_duration"] = seconds_to_hm(t.pop("seconds_total"))

        # Muita faixa de vinil não tem duração cadastrada no Discogs. Pra
        # essas, estima (média das faixas do álbum, ou da coleção se nenhuma
        # faixa do álbum tiver duração) — marcada como estimada pra UI
        # destacar (mostrar em vermelho) em vez de fingir que é um dado real
        # do Discogs. Mesma estimativa usada em plays.py ao gravar o play
        # dessa faixa (ver track_duration.py) — os dois nunca divergem.
        avg_duration_seconds = estimate_avg_duration_seconds(cur, release_id)

    for t in tracks:
        if t["duration_seconds"] is None and t["type_"] == "track":  # cabeçalho/index não se toca
            t["duration_estimated"] = True
            if avg_duration_seconds is not None:
                t["duration_seconds"] = avg_duration_seconds
                t["duration"] = seconds_to_duration_text(avg_duration_seconds)
        else:
            t["duration_estimated"] = False

    return {
        "release": release,
        "media_type": media_type,
        "main_artists": main_artists,
        "participants": participants,
        "labels": labels,
        "formats": formats,
        "genres": genres,
        "styles": styles,
        "copies": copies,
        "tracks": tracks,
        "play_stats": {
            "play_count": release_stats["play_count"],
            "duration": seconds_to_hm(release_stats["seconds_total"]),
        },
    }
