"""Registro de execuções (backend/app/routers/plays.py): faixa a faixa e
várias de uma vez (lado do LP / disco inteiro), contra o banco de teste."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.importer.import_collection import import_release

from .fixtures import make_release


@pytest.fixture()
def client(db_conn):
    from backend.app.main import app

    with db_conn.cursor() as cur:
        import_release(cur, make_release())
    db_conn.commit()
    with TestClient(app) as c:
        yield c


def _track_ids(db_conn) -> list[int]:
    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM tracks WHERE release_id = 1000 AND type_ = 'track' ORDER BY sort_order")
        return [r[0] for r in cur.fetchall()]


def _plays(db_conn) -> int:
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM play_events")
        return cur.fetchone()[0]


def test_registra_varias_faixas(client, db_conn):
    ids = _track_ids(db_conn)
    r = client.post("/api/plays/batch", json={"track_ids": ids})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == len(ids)
    assert body["duration"]["total_seconds"] == sum(p["duration_seconds"] for p in body["plays"])
    assert _plays(db_conn) == len(ids)
    top = client.get("/api/stats/topbar").json()
    assert top["vinyl_tracks_played"] == len(ids)


def test_lote_e_tudo_ou_nada(client, db_conn):
    ids = _track_ids(db_conn)
    r = client.post("/api/plays/batch", json={"track_ids": ids + [999999]})
    assert r.status_code == 404
    assert _plays(db_conn) == 0  # nenhuma gravada


def test_lote_recusa_lista_vazia_ou_repetida(client, db_conn):
    ids = _track_ids(db_conn)
    assert client.post("/api/plays/batch", json={"track_ids": []}).status_code == 400
    assert client.post("/api/plays/batch", json={"track_ids": [ids[0], ids[0]]}).status_code == 400
    assert _plays(db_conn) == 0


def test_faixa_unica_continua_igual(client, db_conn):
    ids = _track_ids(db_conn)
    r = client.post("/api/plays", json={"track_id": ids[0]})
    assert r.status_code == 200
    assert r.json()["track_stats"]["play_count"] == 1
