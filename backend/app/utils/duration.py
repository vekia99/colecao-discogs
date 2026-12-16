"""Conversão da duração textual do Discogs ("3:45", "1:02:33") para segundos."""

from __future__ import annotations


def duration_to_seconds(text: str | None) -> int | None:
    """"3:45" -> 225. "1:02:33" -> 3753. None/"" /formato inválido -> None
    (bastante faixa de vinil não tem duração cadastrada no Discogs)."""
    if not text:
        return None
    parts = text.strip().split(":")
    if not (1 <= len(parts) <= 3) or not all(p.isdigit() for p in parts):
        return None
    parts = [int(p) for p in parts]
    seconds = 0
    for p in parts:
        seconds = seconds * 60 + p
    return seconds


def seconds_to_hm(total_seconds: int) -> dict:
    """3753 -> {"hours": 1, "minutes": 2, "seconds": 33, "total_seconds": 3753}"""
    total_seconds = int(total_seconds or 0)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return {"hours": hours, "minutes": minutes, "seconds": seconds, "total_seconds": total_seconds}


def seconds_to_duration_text(total_seconds: int) -> str:
    """225 -> "3:45". 3753 -> "1:02:33". Espelha o formato "M:SS"/"H:MM:SS"
    que o Discogs usa em tracks.duration, pra faixa estimada parecer com as
    demais."""
    total_seconds = int(round(total_seconds or 0))
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
