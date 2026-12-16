"""Testa a API de cadastro/edição (backend/app/routers/editor.py) contra o
banco de teste isolado (ver conftest.py) — nunca contra dado real.

Foco: editar/criar/excluir dado do Discogs sem nunca perder histórico de
audição, e álbum cadastrado à mão sobrevivendo a uma reimportação."""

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


def _register_play(db_conn, track_id: int, release_id: int = 1000):
    with db_conn.cursor() as cur:
        cur.execute(
            """INSERT INTO play_events (track_id, release_id, media_type, duration_seconds)
               VALUES (%s, %s, 'Vinyl', 200)""",
            (track_id, release_id),
        )
    db_conn.commit()


def _payload(client, release_id: int = 1000) -> dict:
    data = client.get(f"/api/editor/releases/{release_id}").json()
    for key in ("release_id", "manual", "corrections_count"):
        data.pop(key)
    return data


def test_editar_mantem_track_ids_e_historico(client, db_conn):
    body = _payload(client)
    first_id = body["tracks"][0]["track_id"]
    _register_play(db_conn, first_id)

    body["title"] = "Título Corrigido"
    body["tracks"][0]["title"] = "Faixa Um (corrigida)"
    body["tracks"].append({"track_id": None, "position": "B1", "type_": "track", "title": "Bônus", "duration": "2:10"})
    r = client.put("/api/editor/releases/1000", json=body)
    assert r.status_code == 200, r.text

    after = client.get("/api/editor/releases/1000").json()
    assert after["title"] == "Título Corrigido"
    assert after["tracks"][0]["track_id"] == first_id
    assert after["tracks"][0]["play_count"] == 1
    assert [t["title"] for t in after["tracks"]][-1] == "Bônus"


def test_nao_exclui_faixa_com_historico(client, db_conn):
    body = _payload(client)
    _register_play(db_conn, body["tracks"][0]["track_id"])

    body["tracks"] = body["tracks"][1:]
    r = client.put("/api/editor/releases/1000", json=body)
    assert r.status_code == 409
    assert len(client.get("/api/editor/releases/1000").json()["tracks"]) == 3  # nada mudou (transação desfeita)


def test_exclui_faixa_sem_historico(client):
    body = _payload(client)
    body["tracks"] = body["tracks"][:2]
    assert client.put("/api/editor/releases/1000", json=body).status_code == 200
    assert len(client.get("/api/editor/releases/1000").json()["tracks"]) == 2


def test_duracao_invalida_e_recusada(client):
    body = _payload(client)
    body["tracks"][0]["duration"] = "3 minutos"
    assert client.put("/api/editor/releases/1000", json=body).status_code == 422


def test_cria_album_manual_que_sobrevive_a_reimportacao(client, db_conn):
    body = _payload(client)
    body.update(title="Álbum Manual", artists=[{"artist_id": None, "name": "Artista Novo", "role": None}])
    body["tracks"] = [{"track_id": None, "position": "A1", "type_": "track", "title": "Única", "duration": "5:00"}]
    r = client.post("/api/editor/releases", json=body)
    assert r.status_code == 200, r.text
    new_id = r.json()["release_id"]
    assert new_id < 0

    # reimportação do Discogs não toca em id negativo
    with db_conn.cursor() as cur:
        import_release(cur, make_release())
    db_conn.commit()

    manual = client.get(f"/api/editor/releases/{new_id}").json()
    assert manual["manual"] is True
    assert manual["title"] == "Álbum Manual"
    assert manual["artists"][0]["artist_id"] < 0
    albums = client.get("/api/albums", params={"q": "Manual"}).json()["items"]
    assert [a["release_id"] for a in albums] == [new_id]


def test_nao_exclui_album_com_historico(client, db_conn):
    body = _payload(client)
    _register_play(db_conn, body["tracks"][0]["track_id"])
    assert client.delete("/api/editor/releases/1000").status_code == 409
    assert client.get("/api/editor/releases/1000").status_code == 200


def test_exclui_album_sem_historico(client):
    assert client.delete("/api/editor/releases/1000").status_code == 200
    assert client.get("/api/editor/releases/1000").status_code == 404


def test_edicao_de_album_do_discogs_vira_correcao_e_sobrevive_a_reimportacao(client, db_conn):
    body = _payload(client)
    first_id = body["tracks"][0]["track_id"]
    body["year"] = 2006
    body["styles"] = ["MPB"]
    body["tracks"][0]["title"] = "Faixa Um (corrigida)"
    assert client.put("/api/editor/releases/1000", json=body).status_code == 200

    with db_conn.cursor() as cur:
        cur.execute("SELECT entity, field FROM corrections ORDER BY entity, field")
        # só o que mudou vira correção (título, país, artistas... não)
        assert cur.fetchall() == [("release", "styles"), ("release", "year"), ("track", "title")]

    with db_conn.cursor() as cur:
        import_release(cur, make_release())  # Discogs: year 1999, style "Test"
    db_conn.commit()

    after = client.get("/api/editor/releases/1000").json()
    assert after["year"] == 2006
    assert after["styles"] == ["MPB"]
    assert after["tracks"][0]["track_id"] == first_id
    assert after["tracks"][0]["title"] == "Faixa Um (corrigida)"
    assert after["genres"] == ["Rock"]  # campo não editado continua seguindo o Discogs


def test_ranking_de_artistas_conta_o_artista_da_faixa(client, db_conn):
    """Coletânea ("Various"): cada faixa conta para o artista dela; faixa
    sem artista próprio conta para o do álbum; sub-faixa, para o da obra."""
    comp = make_release(
        release_id=2000,
        title="Coletânea",
        tracks=[
            {"position": "A1", "type_": "track", "title": "Um", "duration": "3:00",
             "artists": [{"id": 301, "name": "Cantora A", "anv": "", "join": ""}]},
            {"position": "A2", "type_": "track", "title": "Dois", "duration": "3:00"},
            {"position": "", "type_": "index", "title": "Medley", "duration": "",
             "artists": [{"id": 302, "name": "Cantor B", "anv": "", "join": ""}],
             "sub_tracks": [{"position": "A3.1", "type_": "track", "title": "Parte", "duration": "2:00"}]},
        ],
    )
    comp["artists"] = [{"id": 194, "name": "Various", "anv": "", "role": "", "join": ""}]
    with db_conn.cursor() as cur:
        import_release(cur, comp)
        cur.execute("SELECT position, id FROM tracks WHERE release_id = 2000 AND type_ = 'track'")
        ids = dict(cur.fetchall())
    db_conn.commit()
    for pos in ("A1", "A1", "A2", "A3.1"):
        _register_play(db_conn, ids[pos], release_id=2000)

    items = {i["artist_name"]: i["play_count"] for i in client.get("/api/stats/top", params={"by": "artist"}).json()["items"]}
    assert items == {"Cantora A": 2, "Various": 1, "Cantor B": 1}


def test_editar_faixa_completa_vira_correcao_e_sobrevive(client, db_conn):
    track_id = _payload(client)["tracks"][1]["track_id"]
    t = client.get(f"/api/editor/tracks/{track_id}").json()
    assert t["title"] == "Faixa Dois" and t["credits"] == [] and t["corrected_fields"] == []

    body = {
        "position": "A2", "title": "Faixa Dois (certa)", "duration": "3:31", "section": "Lado A", "work": None,
        "artists": [{"name": "Cantor Convidado"}],
        "credits": [{"name": "Compositora X", "role": "Written-By"}, {"name": "Baixista Y", "role": "Bass"}],
    }
    assert client.put(f"/api/editor/tracks/{track_id}", json=body).status_code == 200
    t = client.get(f"/api/editor/tracks/{track_id}").json()
    assert sorted(t["corrected_fields"]) == ["artists", "credits", "duration", "section", "title"]

    with db_conn.cursor() as cur:
        import_release(cur, make_release())  # Discogs de novo
    db_conn.commit()
    t = client.get(f"/api/editor/tracks/{track_id}").json()
    assert t["title"] == "Faixa Dois (certa)" and t["duration"] == "3:31"
    assert [c["name"] for c in t["credits"]] == ["Compositora X", "Baixista Y"]
    assert [a["name"] for a in t["artists"]] == ["Cantor Convidado"]

    # a ficha da faixa no detalhe do álbum mostra os créditos novos
    album = client.get("/api/albums/1000").json()
    shown = next(x for x in album["tracks"] if x["track_id"] == track_id)
    assert {c["name"] for c in shown["credits"]} == {"Compositora X", "Baixista Y"}


def test_voltar_aos_dados_do_discogs_na_faixa_e_no_album(client, db_conn):
    payload = _payload(client)
    track_id = payload["tracks"][0]["track_id"]
    _register_play(db_conn, track_id)
    client.put(f"/api/editor/tracks/{track_id}", json={"position": "A1", "title": "Editada", "duration": "9:99"})
    assert client.put(f"/api/editor/tracks/{track_id}",
                      json={"position": "A1", "title": "Editada", "duration": "9:00"}).status_code == 200
    payload["year"] = 2020
    client.put("/api/editor/releases/1000", json=payload)
    assert client.get("/api/editor/releases/1000").json()["corrections_count"] >= 3

    assert client.post(f"/api/editor/tracks/{track_id}/restore").status_code == 200
    t = client.get(f"/api/editor/tracks/{track_id}").json()
    assert (t["title"], t["duration"], t["corrected_fields"]) == ("Faixa Um", "3:00", [])
    assert t["play_count"] == 1  # histórico intacto, mesma faixa
    assert client.get("/api/editor/releases/1000").json()["year"] == 2020  # correção do álbum continua

    r = client.post("/api/editor/releases/1000/restore").json()
    assert r["removed"] >= 1
    album = client.get("/api/editor/releases/1000").json()
    assert album["year"] == 1999 and album["corrections_count"] == 0


def test_dados_extras_do_album_e_da_copia(client, db_conn):
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO collection_items (instance_id, release_id) VALUES (777, 1000)")
    db_conn.commit()
    body = _payload(client)
    body["companies"] = [{"name": "Fábrica", "entity_type_name": "Pressed By"}]
    body["identifiers"] = [{"type": "Barcode", "description": None, "value": "789"}]
    body["copies"] = [{"instance_id": 777, "media_condition": "Mint (M)", "notes": "Lacrado", "user_rating": 5}]
    assert client.put("/api/editor/releases/1000", json=body).status_code == 200
    after = client.get("/api/editor/releases/1000").json()
    assert after["companies"] == [{"name": "Fábrica", "entity_type_name": "Pressed By"}]
    assert after["copies"][0]["media_condition"] == "Mint (M)" and after["copies"][0]["user_rating"] == 5
    with db_conn.cursor() as cur:
        cur.execute("SELECT entity, field FROM corrections WHERE entity IN ('copy') ORDER BY field")
        assert cur.fetchall() == [("copy", "media_condition"), ("copy", "notes"), ("copy", "user_rating")]
