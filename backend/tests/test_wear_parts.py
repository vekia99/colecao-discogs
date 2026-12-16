"""Agulha (vinil) e laser (CD): cada um desconta só as execuções da sua
mídia desde a data da troca, mais o uso anterior ao cadastro
(backend/app/utils/wear_parts.py)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.importer.import_collection import import_release

from .fixtures import make_release


@pytest.fixture()
def client(db_conn):
    from backend.app.main import app

    cd = make_release(release_id=2000, title="Álbum em CD")
    cd["formats"] = [{"name": "CD", "qty": "1", "text": "", "descriptions": ["Album"]}]
    with db_conn.cursor() as cur:
        import_release(cur, make_release())  # vinil
        import_release(cur, cd)
    db_conn.commit()
    with TestClient(app) as c:
        yield c


def _play_all(client, db_conn, release_id: int) -> int:
    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM tracks WHERE release_id = %s AND type_ = 'track'", (release_id,))
        ids = [r[0] for r in cur.fetchall()]
    r = client.post("/api/plays/batch", json={"track_ids": ids})
    assert r.status_code == 200
    return r.json()["duration"]["total_seconds"]


def _cadastrar(client, part: str, prior: int = 0) -> dict:
    r = client.post(
        f"/api/{part}",
        json={"model": f"modelo {part}", "useful_life_minutes": 1000, "replaced_at": "2000-01-01", "prior_usage_seconds": prior},
    )
    assert r.status_code == 200
    return r.json()


def test_sem_cadastro_devolve_none(client):
    assert client.get("/api/laser").json() is None
    assert client.get("/api/needle").json() is None


def test_laser_conta_so_cd_e_agulha_so_vinil(client, db_conn):
    vinyl_s = _play_all(client, db_conn, 1000)
    cd_s = _play_all(client, db_conn, 2000)
    assert vinyl_s > 0 and cd_s > 0

    laser = _cadastrar(client, "laser", prior=600)
    needle = _cadastrar(client, "needle")
    assert laser["used"]["total_seconds"] == cd_s + 600  # execuções já registradas + uso anterior
    assert needle["used"]["total_seconds"] == vinyl_s
    assert laser["remaining"]["total_seconds"] == 1000 * 60 - cd_s - 600

    top = client.get("/api/stats/topbar").json()
    assert top["laser"]["total_seconds"] == cd_s
    assert top["needle"]["total_seconds"] == vinyl_s
    assert top["total"]["total_seconds"] == cd_s + vinyl_s


def test_troca_de_laser_guarda_historico_e_zera_uso(client, db_conn):
    _play_all(client, db_conn, 2000)
    _cadastrar(client, "laser")
    r = client.post(
        "/api/laser",
        json={"model": "novo", "useful_life_minutes": 500, "replaced_at": "2999-01-01", "prior_usage_seconds": 0},
    )
    assert r.json()["used"]["total_seconds"] == 0
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE is_current) FROM lasers")
        assert cur.fetchone() == (2, 1)


def test_vida_util_invalida(client):
    r = client.post("/api/laser", json={"useful_life_minutes": 0, "replaced_at": "2000-01-01"})
    assert r.status_code == 422
