"""Estimativa de duração pra faixa sem `duration` cadastrada no Discogs
(comum em vinil). Única fonte dessa lógica — usada tanto pra exibição
(albums.py, pra mostrar uma duração em vez de "—") quanto pro snapshot
gravado em play_events no momento do play (plays.py), pra uma faixa sem
duração conhecida ainda descontar minutos reais da vida útil da agulha em
vez de contar 0."""

from __future__ import annotations

from backend.app.utils.duration import duration_to_seconds


def estimate_avg_duration_seconds(cur, release_id: int) -> int | None:
    """Média das faixas do mesmo álbum que têm duração conhecida (só faixas
    de verdade — a duração de um "index" já é a soma das sub-faixas); se
    nenhuma tiver (álbum inteiro sem duração cadastrada), cai pra média de
    toda a coleção. None só se a coleção inteira não tiver nenhuma duração
    cadastrada (não deveria acontecer na prática)."""
    cur.execute(
        """SELECT duration FROM tracks
            WHERE release_id = %s AND type_ = 'track' AND duration IS NOT NULL AND duration <> ''""",
        (release_id,),
    )
    album_durations = [duration_to_seconds(r["duration"]) for r in cur.fetchall()]
    album_durations = [s for s in album_durations if s is not None]
    if album_durations:
        return round(sum(album_durations) / len(album_durations))

    cur.execute("SELECT duration FROM tracks WHERE type_ = 'track' AND duration IS NOT NULL AND duration <> ''")
    collection_durations = [duration_to_seconds(r["duration"]) for r in cur.fetchall()]
    collection_durations = [s for s in collection_durations if s is not None]
    if collection_durations:
        return round(sum(collection_durations) / len(collection_durations))

    return None
