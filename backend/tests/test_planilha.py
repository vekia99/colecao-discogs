"""Testa a planilha da coleção (exportar_planilha.py / importar_planilha.py)
contra o banco de teste isolado (ver conftest.py) — nunca contra dado real.

Foco: exportar e importar sem editar não muda nada; cada edição na planilha
vira correção, aparece igual na próxima exportação e sobrevive a uma nova
importação do Discogs; nada que não seja edição do usuário vira correção.
"""

from __future__ import annotations

import pytest

from backend.importer import importar_planilha as I
from backend.importer import planilha as P
from backend.importer.import_collection import import_release, upsert_collection_item

from .fixtures import make_release


def _release():
    r = make_release(
        tracks=[
            {"position": "", "type_": "heading", "title": "Lado A", "duration": ""},
            {"position": "A1", "type_": "track", "title": "Faixa Um", "duration": "3:00",
             "extraartists": [{"id": 50, "name": "Fulano Compositor", "anv": "", "role": "Written-By"}]},
            {"position": "", "type_": "index", "title": "Suíte", "duration": "",
             "sub_tracks": [{"position": "A2.1", "type_": "track", "title": "Parte 1", "duration": "2:00"},
                            {"position": "A2.2", "type_": "track", "title": "Parte 2", "duration": "2:30"}]},
            {"position": "B1", "type_": "track", "title": "Faixa Três", "duration": "4:00",
             "artists": [{"id": 60, "name": "Convidado (2)", "anv": "", "join": ""}]},
        ]
    )
    r["extraartists"] = [
        {"id": 70, "name": "Produtor Geral", "anv": "", "role": "Producer", "tracks": ""},
        {"id": 71, "name": "Earth, Wind & Fire", "anv": "", "role": "Arranged By", "tracks": "A1"},
    ]
    r["labels"] = [{"id": 1, "name": "Selo Teste", "catno": "423.023"}]
    r["companies"] = [{"name": "Fábrica X", "entity_type_name": "Pressed By"}]
    r["identifiers"] = [{"type": "Barcode", "description": "Text", "value": "789"}]
    r["released"] = "1999-05-00"
    r["master_id"] = 77  # tem lançamento original -> a planilha mostra ano_original
    return r


@pytest.fixture()
def conn(db_conn):
    with db_conn.cursor() as cur:
        import_release(cur, _release(), original_year=1980)
        upsert_collection_item(cur, 555, 1000, 5, "2024-01-01T10:00:00-08:00", 4,
                               folder_name="LPs", media_condition="Very Good (VG)")
    db_conn.commit()
    return db_conn


def _csv(conn):
    """A planilha como o usuário a teria: só as colunas, valores em texto."""
    return [{k: "" if r.get(k) is None else str(r[k]) for k in P.COLUNAS} for r in P.render(conn)]


def _edit(rows, col, value, faixa_n=None):
    for r in rows:
        if faixa_n is None or r["faixa_n"] == str(faixa_n):
            r[col] = value
    return rows


def _apply(conn, rows):
    plan = I.plan_changes(conn, rows)
    I.apply_plan(conn, plan)
    return plan


def test_exportar_e_importar_sem_editar_nao_muda_nada(conn):
    plan = I.plan_changes(conn, _csv(conn))
    assert plan.changes == [] and plan.new_tracks == [] and plan.warnings == []


def test_planilha_remontada_segue_o_formato_do_script(conn):
    rows = {r["faixa_n"]: r for r in _csv(conn)}
    assert rows["1"]["secao"] == "Lado A"
    assert rows["1"]["creditos_faixa"] == "Written-By: Fulano Compositor | Arranged By: Earth, Wind & Fire"
    assert rows["1"]["compositores"] == "Fulano Compositor"
    assert rows["2"]["obra"] == "Suíte" and rows["2"]["posicao"] == "A2.1"
    assert rows["4"]["artista_faixa"] == "Convidado"          # "(2)" de desambiguação some
    assert rows["1"]["creditos_disco"] == "Producer: Produtor Geral"
    assert rows["1"]["catalogo"] == "423.023"
    assert rows["1"]["ano_original"] == "1980"
    assert rows["1"]["data_adicao"] == "2024-01-01"
    assert rows["1"]["Media Condition"] == "Very Good (VG)"


def test_edicoes_viram_correcoes_e_sobrevivem_a_reimportacao(conn):
    rows = _csv(conn)
    _edit(rows, "ano", "2006")
    _edit(rows, "estilos", "MPB, Samba")
    _edit(rows, "titulo_faixa", "Faixa Um (corrigida)", faixa_n=1)
    _edit(rows, "artista_faixa", "Convidado Certo", faixa_n=4)
    _edit(rows, "creditos_disco", "Producer: Produtor Geral | Mixed By: Novo Mixador")
    _edit(rows, "creditos_faixa", "Written-By: Fulano Compositor, Ciclano | Arranged By: Earth, Wind & Fire", faixa_n=1)
    _edit(rows, "gravadoras", "Selo Novo")
    _edit(rows, "empresas", "Pressed By: Fábrica Y")
    _edit(rows, "Notes", "Sem chiado")
    _edit(rows, "obra", "Suíte Nº 1", faixa_n=2)
    _edit(rows, "ano_original", "1975")
    plan = _apply(conn, rows)
    assert not plan.warnings, plan.warnings

    # a próxima exportação já mostra tudo igual à planilha editada...
    assert I.plan_changes(conn, rows).changes == []

    # ...e continua igual depois de baixar do Discogs de novo
    with conn.cursor() as cur:
        import_release(cur, _release(), original_year=1980)
        upsert_collection_item(cur, 555, 1000, 5, "2024-01-01T10:00:00-08:00", 4,
                               folder_name="LPs", media_condition="Very Good (VG)")
    conn.commit()
    after = I.plan_changes(conn, rows)
    # nada a gravar (a planilha já aplicada só tem colunas calculadas desatualizadas)
    assert after.changes == [] and after.new_tracks == []
    exported = {r["faixa_n"]: r for r in _csv(conn)}
    assert exported["1"]["ano"] == "2006"
    assert exported["1"]["creditos_disco"] == "Producer: Produtor Geral | Mixed By: Novo Mixador"
    assert exported["4"]["artista_faixa"] == "Convidado Certo"
    assert exported["1"]["Notes"] == "Sem chiado"
    assert exported["2"]["obra"] == "Suíte Nº 1"
    assert exported["1"]["ano_original"] == "1975"


def test_ano_original_preenchido_em_album_sem_master(db_conn):
    with db_conn.cursor() as cur:
        import_release(cur, make_release())  # sem master no Discogs
        upsert_collection_item(cur, 556, 1000, 0, None, None)
    db_conn.commit()
    rows = _edit(_csv(db_conn), "ano_original", "1983")
    _apply(db_conn, rows)
    assert {r["ano_original"] for r in _csv(db_conn)} == {"1983"}
    assert I.plan_changes(db_conn, rows).changes == []


def test_credito_existente_mantem_id_do_discogs(conn):
    rows = _edit(_csv(conn), "creditos_disco", "Producer: Produtor Geral | Mixed By: Novo")
    _apply(conn, rows)
    with conn.cursor() as cur:
        cur.execute("SELECT artist_id, name, role FROM extraartists WHERE release_id = 1000 ORDER BY id")
        credits = cur.fetchall()
    assert (70, "Produtor Geral", "Producer") in credits   # mesmo artista do Discogs
    assert any(name == "Novo" and artist_id < 0 for artist_id, name, _ in credits)  # novo: id manual
    assert any(name == "Earth, Wind & Fire" for _, name, _ in credits)  # crédito de faixa intocado


def test_numero_alterado_pelo_libreoffice_e_data_encurtada_sao_ignorados(conn):
    rows = _edit(_csv(conn), "catalogo", "423023")
    _edit(rows, "data_lancamento", "1999")
    plan = I.plan_changes(conn, rows)
    assert plan.changes == []
    assert len(plan.warnings) == 2


def test_colunas_calculadas_nao_viram_edicao(conn):
    # crédito novo: "compositores" fica desatualizada na planilha, mas não
    # desfaz nada, nem importando a mesma planilha de novo
    rows = _edit(_csv(conn), "creditos_faixa",
                 "Written-By: Fulano Compositor, Ciclano | Arranged By: Earth, Wind & Fire", faixa_n=1)
    _edit(rows, "duracao", "3:15", faixa_n=1)  # duracao_seg fica desatualizada
    _apply(conn, rows)
    again = I.plan_changes(conn, rows)
    assert again.changes == []
    exported = {r["faixa_n"]: r for r in _csv(conn)}
    assert exported["1"]["compositores"] == "Fulano Compositor, Ciclano"
    assert exported["1"]["duracao_seg"] == "195"

    # mexer só na coluna calculada: aviso dizendo onde editar, nada gravado
    rows = _edit(_csv(conn), "compositores", "Outro Nome", faixa_n=1)
    plan = I.plan_changes(conn, rows)
    assert plan.changes == [] and "creditos_faixa" in plan.warnings[0]


def test_valores_diferentes_no_mesmo_disco_viram_aviso(conn):
    rows = _edit(_csv(conn), "ano", "2001", faixa_n=1)
    _edit(rows, "ano", "2002", faixa_n=2)
    plan = I.plan_changes(conn, rows)
    assert plan.changes == [] and "valores diferentes" in plan.warnings[0]


def test_faixa_nova_na_planilha(conn):
    rows = _csv(conn)
    extra = dict(rows[-1], faixa_n="5", posicao="B2", titulo_faixa="Bônus", duracao="1:30")
    plan = _apply(conn, rows + [extra])
    assert len(plan.new_tracks) == 1
    with conn.cursor() as cur:
        import_release(cur, _release(), original_year=1980)  # Discogs não conhece a faixa nova
        cur.execute("SELECT title FROM tracks WHERE release_id = 1000 AND position = 'B2'")
        assert cur.fetchone()[0] == "Bônus"  # preservada pela correção


def test_colunas_filtra_as_alteracoes(conn):
    rows = _edit(_csv(conn), "ano", "2006")
    _edit(rows, "pais", "Portugal")
    plan = I.plan_changes(conn, rows)
    plan.only_columns({"pais"})
    assert [ch["col"] for ch in plan.changes] == ["pais"]


def test_planilha_baixada_do_discogs_nao_desfaz_correcoes(conn):
    """Planilha gerada pelo discogs_colecao.py (só Discogs, sem correções)
    não pode apagar as correções do usuário."""
    _apply(conn, _edit(_csv(conn), "ano", "2006"))
    _apply(conn, _edit(_csv(conn), "titulo_faixa", "Faixa Um (corrigida)", faixa_n=1))

    discogs_puro = [{k: "" if r.get(k) is None else str(r[k]) for k in P.COLUNAS}
                    for r in P.render_discogs_original(conn, 1000).values()]
    _edit(discogs_puro, "pais", "Portugal")  # edição nova de verdade na mesma planilha
    plan = I.plan_changes(conn, discogs_puro)
    assert [ch["col"] for ch in plan.changes] == ["pais"]
    assert sum("correção" in w for w in plan.warnings) == 2  # ano e título mantidos

    plan = I.plan_changes(conn, discogs_puro, keep_discogs=True)
    assert sorted(ch["col"] for ch in plan.changes) == ["ano", "pais", "titulo_faixa"]
