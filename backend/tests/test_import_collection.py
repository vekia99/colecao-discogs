"""Testa a rotina de "baixar do Discogs e substituir a base" (backend/
importer/import_collection.py) contra o banco de teste isolado (ver
conftest.py) — nunca contra dado real.

O foco principal é a garantia mais importante do projeto (ver CLAUDE.md,
seção "Por que a reimportação nunca perde histórico de audição"): reimportar
a coleção NUNCA pode apagar o histórico de audição (play_events), mesmo
quando o Discogs muda o tracklist entre uma importação e outra.
"""

from __future__ import annotations

import sys

from backend.importer.import_collection import import_release

from .fixtures import make_release


def _track_ids_by_position(cur, release_id: int) -> dict:
    cur.execute("SELECT position, id FROM tracks WHERE release_id = %s ORDER BY sort_order", (release_id,))
    return {row[0]: row[1] for row in cur.fetchall()}


def _register_play(cur, track_id: int, release_id: int):
    cur.execute(
        """INSERT INTO play_events (track_id, release_id, media_type, duration_seconds)
           VALUES (%s, %s, 'Vinyl', 200)""",
        (track_id, release_id),
    )


def test_import_release_cria_as_faixas(db_conn):
    with db_conn.cursor() as cur:
        import_release(cur, make_release())
    db_conn.commit()

    with db_conn.cursor() as cur:
        ids = _track_ids_by_position(cur, 1000)
    assert list(ids.keys()) == ["A1", "A2", "A3"]


def test_reimportar_o_mesmo_release_mantem_os_mesmos_track_ids(db_conn):
    with db_conn.cursor() as cur:
        import_release(cur, make_release())
    db_conn.commit()
    with db_conn.cursor() as cur:
        ids_antes = _track_ids_by_position(cur, 1000)

    with db_conn.cursor() as cur:
        import_release(cur, make_release())  # reimporta o mesmo release
    db_conn.commit()
    with db_conn.cursor() as cur:
        ids_depois = _track_ids_by_position(cur, 1000)

    assert ids_antes == ids_depois  # tracks.id não foi recriado


def test_reimportar_com_dado_de_faixa_alterado_preserva_historico(db_conn):
    with db_conn.cursor() as cur:
        import_release(cur, make_release())
    db_conn.commit()

    with db_conn.cursor() as cur:
        track_id = _track_ids_by_position(cur, 1000)["A2"]
        _register_play(cur, track_id, 1000)  # simula uma execução registrada pelo app
    db_conn.commit()

    # Discogs "corrige" título e duração da faixa numa reimportação
    alterado = make_release(
        tracks=[
            {"position": "A1", "type_": "track", "title": "Faixa Um", "duration": "3:00", "extraartists": []},
            {"position": "A2", "type_": "track", "title": "Faixa Dois (Remasterizada)", "duration": "3:45", "extraartists": []},
            {"position": "A3", "type_": "track", "title": "Faixa Três", "duration": "4:00", "extraartists": []},
        ]
    )
    with db_conn.cursor() as cur:
        import_release(cur, alterado)
    db_conn.commit()

    with db_conn.cursor() as cur:
        assert _track_ids_by_position(cur, 1000)["A2"] == track_id  # mesmo id, não recriado

        cur.execute("SELECT title, duration FROM tracks WHERE id = %s", (track_id,))
        title, duration = cur.fetchone()
        assert (title, duration) == ("Faixa Dois (Remasterizada)", "3:45")  # dado novo aplicado

        cur.execute("SELECT COUNT(*) FROM play_events WHERE track_id = %s", (track_id,))
        assert cur.fetchone()[0] == 1  # histórico intacto


def test_reimportar_com_tracklist_menor_preserva_orfa_com_historico_e_remove_a_sem_historico(db_conn):
    with db_conn.cursor() as cur:
        import_release(cur, make_release())
    db_conn.commit()

    with db_conn.cursor() as cur:
        ids = _track_ids_by_position(cur, 1000)
        a2_id, a3_id = ids["A2"], ids["A3"]
        _register_play(cur, a2_id, 1000)  # só A2 tem histórico; A3 não tem
    db_conn.commit()

    # Discogs "corrige" o tracklist pra ter só a primeira faixa
    menor = make_release(tracks=[{"position": "A1", "type_": "track", "title": "Faixa Um", "duration": "3:00", "extraartists": []}])
    with db_conn.cursor() as cur:
        import_release(cur, menor)
    db_conn.commit()

    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM tracks WHERE release_id = 1000")
        restantes = {row[0] for row in cur.fetchall()}

    assert a2_id in restantes  # tem histórico -> preservada (órfã, mas presente)
    assert a3_id not in restantes  # sem histórico -> removida de verdade

    with db_conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM play_events WHERE track_id = %s", (a2_id,))
        assert cur.fetchone()[0] == 1


def test_ficha_tecnica_por_faixa_e_gravada_em_track_artists(db_conn):
    release = make_release(
        tracks=[
            {
                "position": "A1",
                "type_": "track",
                "title": "Faixa Um",
                "duration": "3:00",
                "extraartists": [{"id": 42, "name": "Fulano Compositor", "role": "Written-By"}],
            }
        ]
    )
    with db_conn.cursor() as cur:
        import_release(cur, release)
    db_conn.commit()

    with db_conn.cursor() as cur:
        cur.execute(
            """SELECT ta.name, ta.role FROM tracks t
                 JOIN track_artists ta ON ta.track_id = t.id
                WHERE t.release_id = 1000"""
        )
        assert cur.fetchall() == [("Fulano Compositor", "Written-By")]


def test_rotina_completa_main_baixa_e_substitui_com_discogs_falso(db_conn, monkeypatch):
    """Rehearsal da rotina inteira: roda a mesma função `main()` usada em
    `python backend/importer/import_collection.py --refresh`, só trocando o
    DiscogsClient real por um fake — sem precisar de token nem de rede.
    É a validação mais próxima de "rodar a rotina de verdade" que dá pra
    fazer sem tocar na API real do Discogs."""
    import backend.importer.import_collection as import_mod

    release = make_release(release_id=2000, title="Álbum Baixado De Verdade")

    class FakeDiscogsClient:
        def __init__(self, token):
            self.token = token

        def get_collection_releases(self, username, folder_id=0):
            return [
                {
                    "instance_id": 555,
                    "folder_id": 5,
                    "date_added": "2024-01-01T00:00:00+00:00",
                    "rating": 5,
                    "basic_information": {"id": release["id"], "title": release["title"]},
                    "notes": [{"field_id": 1, "value": "Very Good Plus (VG+)"}, {"field_id": 3, "value": "Sem chiado"}],
                }
            ]

        def get_release(self, release_id):
            assert release_id == release["id"]
            return {**release, "master_id": 77}

        def get_master(self, master_id):
            assert master_id == 77
            return {"id": 77, "year": 1971}

        def get_collection_folders(self, username):
            return [{"id": 0, "name": "All"}, {"id": 5, "name": "LPs"}]

        def get_collection_fields(self, username):
            return [{"id": 1, "name": "Media Condition"}, {"id": 2, "name": "Sleeve Condition"}, {"id": 3, "name": "Notes"}]

    monkeypatch.setattr(import_mod, "DiscogsClient", FakeDiscogsClient)
    monkeypatch.setenv("DISCOGS_TOKEN", "fake-token")
    monkeypatch.setenv("DISCOGS_USERNAME", "fake-user")
    monkeypatch.setattr(sys, "argv", ["import_collection.py", "--refresh"])

    import_mod.main()

    with db_conn.cursor() as cur:
        cur.execute("SELECT title FROM releases WHERE id = %s", (release["id"],))
        assert cur.fetchone()[0] == "Álbum Baixado De Verdade"

        cur.execute("SELECT COUNT(*) FROM collection_items WHERE release_id = %s", (release["id"],))
        assert cur.fetchone()[0] == 1

        cur.execute("SELECT original_year FROM releases WHERE id = %s", (release["id"],))
        assert cur.fetchone()[0] == 1971  # ano do master

        cur.execute("SELECT media_condition, sleeve_condition, notes FROM collection_items WHERE instance_id = 555")
        assert cur.fetchone() == ("Very Good Plus (VG+)", None, "Sem chiado")


def test_subfaixas_de_index_viram_faixas_sem_mudar_o_id_das_outras(db_conn):
    """Cenário real da migração: a importação antiga guardava o "index" (ex.:
    um medley) como uma linha só; a nova abre as sub-faixas. As faixas
    seguintes mudam de ordem, mas o id delas (e o histórico) não pode mudar."""
    antigo = [
        {"position": "A1", "type_": "track", "title": "Abertura", "duration": "3:00"},
        {"position": "", "type_": "index", "title": "Medley", "duration": "6:00"},
        {"position": "A3", "type_": "track", "title": "Final", "duration": "4:00"},
    ]
    with db_conn.cursor() as cur:
        import_release(cur, make_release(tracks=antigo))
        a3_id = _track_ids_by_position(cur, 1000)["A3"]
        _register_play(cur, a3_id, 1000)
    db_conn.commit()

    novo = [
        antigo[0],
        {**antigo[1], "sub_tracks": [
            {"position": "A2.1", "type_": "track", "title": "Parte 1", "duration": ""},
            {"position": "A2.2", "type_": "track", "title": "Parte 2", "duration": ""},
        ]},
        antigo[2],
    ]
    with db_conn.cursor() as cur:
        import_release(cur, make_release(tracks=novo))
    db_conn.commit()

    with db_conn.cursor() as cur:
        cur.execute("SELECT position, type_, title, work FROM tracks WHERE release_id = 1000 ORDER BY sort_order")
        assert cur.fetchall() == [
            ("A1", "track", "Abertura", None),
            ("", "index", "Medley", None),
            ("A2.1", "track", "Parte 1", "Medley"),
            ("A2.2", "track", "Parte 2", "Medley"),
            ("A3", "track", "Final", None),
        ]
        assert _track_ids_by_position(cur, 1000)["A3"] == a3_id
        cur.execute("SELECT COUNT(*) FROM play_events WHERE track_id = %s", (a3_id,))
        assert cur.fetchone()[0] == 1


def test_heading_vira_secao_das_faixas_seguintes(db_conn):
    tracks = [
        {"position": "", "type_": "heading", "title": "Disco 1", "duration": ""},
        {"position": "1-1", "type_": "track", "title": "Um", "duration": "3:00"},
        {"position": "", "type_": "heading", "title": "Disco 2", "duration": ""},
        {"position": "2-1", "type_": "track", "title": "Dois", "duration": "3:00"},
    ]
    with db_conn.cursor() as cur:
        import_release(cur, make_release(tracks=tracks))
        cur.execute("SELECT title, section FROM tracks WHERE type_ = 'track' ORDER BY sort_order")
        assert cur.fetchall() == [("Um", "Disco 1"), ("Dois", "Disco 2")]


def test_correcoes_manuais_sobrevivem_a_reimportacao(db_conn):
    from backend.common import corrections

    with db_conn.cursor() as cur:
        import_release(cur, make_release(year=0))
        a2_id = _track_ids_by_position(cur, 1000)["A2"]
        cur.execute("INSERT INTO collection_items (instance_id, release_id) VALUES (900, 1000)")
        corrections.save(cur, "release", 1000, "year", 2006, source="csv")
        corrections.save(cur, "release", 1000, "styles", ["MPB", "Samba"], source="csv")
        corrections.save(cur, "track", a2_id, "title", "Faixa Dois (corrigida)", source="csv")
        corrections.save(cur, "copy", 900, "notes", "Sem chiados", source="csv")
    db_conn.commit()

    # "baixa do Discogs de novo": dados de lá voltam, correções são reaplicadas
    from backend.importer.import_collection import upsert_collection_item

    with db_conn.cursor() as cur:
        import_release(cur, make_release(year=0))
        upsert_collection_item(cur, 900, 1000, 0, None, None, notes=None)
    db_conn.commit()

    with db_conn.cursor() as cur:
        cur.execute("SELECT year FROM releases WHERE id = 1000")
        assert cur.fetchone()[0] == 2006
        cur.execute("SELECT style FROM styles WHERE release_id = 1000 ORDER BY style")
        assert [r[0] for r in cur.fetchall()] == ["MPB", "Samba"]
        cur.execute("SELECT id, title FROM tracks WHERE position = 'A2'")
        assert cur.fetchone() == (a2_id, "Faixa Dois (corrigida)")
        cur.execute("SELECT notes FROM collection_items WHERE instance_id = 900")
        assert cur.fetchone()[0] == "Sem chiados"


def test_faixa_com_correcao_nao_e_apagada_quando_sai_do_discogs(db_conn):
    from backend.common import corrections

    with db_conn.cursor() as cur:
        import_release(cur, make_release())
        a3_id = _track_ids_by_position(cur, 1000)["A3"]
        corrections.save(cur, "track", a3_id, "title", "Faixa Três (corrigida)")
        import_release(cur, make_release(tracks=[{"position": "A1", "type_": "track", "title": "Faixa Um", "duration": "3:00"}]))
        cur.execute("SELECT id FROM tracks WHERE release_id = 1000")
        assert a3_id in {r[0] for r in cur.fetchall()}
