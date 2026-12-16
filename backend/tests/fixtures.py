"""Payloads falsos no mesmo formato que a API do Discogs devolve — pra
testar o importador sem precisar de rede nem de token real."""

from __future__ import annotations

DEFAULT_TRACKLIST = [
    {"position": "A1", "type_": "track", "title": "Faixa Um", "duration": "3:00", "extraartists": []},
    {"position": "A2", "type_": "track", "title": "Faixa Dois", "duration": "3:30", "extraartists": []},
    {"position": "A3", "type_": "track", "title": "Faixa Três", "duration": "4:00", "extraartists": []},
]


def make_release(release_id: int = 1000, title: str = "Álbum de Teste", year: int = 1999, tracks=None) -> dict:
    """Um release no formato devolvido por `GET /releases/{id}` do Discogs
    (ver backend/importer/discogs_client.py) — só os campos que
    import_release() de fato lê."""
    return {
        "id": release_id,
        "master_id": None,
        "master_url": None,
        "title": title,
        "year": year,
        "country": "Brazil",
        "released": str(year),
        "released_formatted": str(year),
        "notes": "",
        "data_quality": "Correct",
        "status": "Accepted",
        "uri": f"https://www.discogs.com/release/{release_id}",
        "resource_url": f"https://api.discogs.com/releases/{release_id}",
        "community": {"have": 1, "want": 1, "rating": {"average": 4.0, "count": 1}},
        "artists": [{"id": 1, "name": "Artista Teste", "anv": "", "role": "", "join": ""}],
        "extraartists": [],
        "labels": [{"id": 1, "name": "Selo Teste", "catno": "TEST-001"}],
        "companies": [],
        "genres": ["Rock"],
        "styles": ["Test"],
        "formats": [{"name": "Vinyl", "qty": "1", "text": "", "descriptions": ["LP"]}],
        "identifiers": [],
        "images": [],
        "tracklist": DEFAULT_TRACKLIST if tracks is None else tracks,
    }
