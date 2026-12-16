"""A planilha da coleção (CSV, uma linha por faixa) — mesmo formato gerado
pelo script do usuário `discogs_colecao.py` (neste diretório: baixa a
coleção do Discogs e grava `discogs_colecao.csv`, separador ";").

Este módulo REMONTA essa planilha a partir do banco: monta, para cada
álbum, um dicionário no mesmo formato que a API do Discogs devolve (com os
valores efetivos do banco, ou seja, Discogs + correções do usuário) e passa
pela função do próprio script (`linhas_do_disco`), importada dele — uma
única implementação do formato.

Usos:
  - exportar_planilha.py: gera a planilha do banco (pra editar no LibreOffice);
  - importar_planilha.py: remonta a planilha do banco e compara com a
    planilha editada pelo usuário — o que difere é edição dele.

Cada linha remontada traz também chaves internas (começam com "_") com os
ids do banco (release, cópia, faixa) — não vão para o CSV.
"""

from __future__ import annotations

import re
from zoneinfo import ZoneInfo

from psycopg2.extras import RealDictCursor

# A formatação vem do próprio script do usuário (discogs_colecao.py, neste
# mesmo diretório): é ele que define o formato da planilha. Nada aqui
# reimplementa essas regras — por isso a planilha remontada do banco é
# igual à que o script gera do Discogs.
from backend.importer.discogs_colecao import (  # noqa: E402  (reexportados para quem usa este módulo)
    COLUNAS_DISCO,
    COLUNAS_FAIXA,
    COLUNAS_FINAIS,
    RE_COMPOSITOR,
    achatar_faixas,
    compositores,
    faixas_do_credito,
    formatar_creditos,
    juntar_artistas,
    limpa,
    linhas_do_disco,
    nome_artista,
    segundos,
)

# --------------------------------------------------------------------------
# Banco -> formato do Discogs (adição deste projeto)
# --------------------------------------------------------------------------

# campos de coleção por cópia: id do campo no Discogs -> (nome/coluna na planilha, coluna do banco)
CAMPOS_USUARIO = {
    1: ("Media Condition", "media_condition"),
    2: ("Sleeve Condition", "sleeve_condition"),
    3: ("Notes", "notes"),
}
NOMES_CAMPOS = {fid: nome for fid, (nome, _) in CAMPOS_USUARIO.items()}
COLUNAS = COLUNAS_DISCO + COLUNAS_FAIXA + [NOMES_CAMPOS[k] for k in sorted(NOMES_CAMPOS)] + COLUNAS_FINAIS

# o Discogs devolve as datas da coleção no fuso do servidor dele (EUA,
# Pacífico); o script corta os 10 primeiros caracteres, então o dia é o de lá
_FUSO_DISCOGS = ZoneInfo("America/Los_Angeles")


def _artista(row, join_key="join_relation"):
    return {"id": row["artist_id"], "name": row["name"] or "", "anv": row.get("anv") or "",
            "join": row.get(join_key) or "", "role": row.get("role") or "", "tracks": row.get("tracks") or ""}


def _tracklist(tracks: list[dict], artists_by_track: dict) -> list[dict]:
    """Linhas de `tracks` (ordem de exibição) -> tracklist aninhado do
    Discogs: cabeçalhos, index com sub_tracks (as faixas com `work`
    preenchido logo abaixo do index — o importador grava `work` só nas
    sub-faixas) e faixas."""
    tracklist, index = [], None
    for t in tracks:
        credits = [_artista(a) for a in artists_by_track.get(t["id"], []) if not a["is_main"]]
        main = [_artista(a) for a in artists_by_track.get(t["id"], []) if a["is_main"]]
        node = {"type_": t["type_"] or "track", "position": t["position"] or "", "title": t["title"] or "",
                "duration": t["duration"] or "", "extraartists": credits, "artists": main, "_track_id": t["id"],
                "_work": t["work"] or "", "_section": t["section"] or ""}
        if node["type_"] == "heading":
            tracklist.append(node)
            index = None
        elif node["type_"] == "index":
            node["sub_tracks"] = []
            tracklist.append(node)
            index = node
        elif index is not None and t["work"]:
            index["sub_tracks"].append(node)
        else:
            tracklist.append(node)
            index = None
    # index sem sub-faixas: o script trata como uma faixa comum
    for node in tracklist:
        if node["type_"] == "index" and not node["sub_tracks"]:
            del node["sub_tracks"]
    return tracklist


def _discogs_order(values: list[str], raw: list | None) -> list[str]:
    """Gêneros/estilos na ordem do Discogs (o banco não guarda ordem) quando
    são os mesmos de lá; se foram corrigidos, ordem alfabética."""
    if raw and sorted(raw) == sorted(values):
        return list(raw)
    return sorted(values)


def release_from_db(c, release_id: int) -> dict | None:
    """Um release no formato de `GET /releases/{id}` do Discogs, montado com
    os valores EFETIVOS do banco (Discogs + correções). `c`: cursor de dict."""
    c.execute(
        """SELECT id, title, year, released, country, notes, master_id, data_quality, discogs_uri,
                  community_have, community_want, rating_average,
                  raw_json->'genres' AS raw_genres, raw_json->'styles' AS raw_styles
             FROM releases WHERE id = %s""",
        (release_id,),
    )
    r = c.fetchone()
    if not r:
        return None
    q = lambda sql: (c.execute(sql, (release_id,)), c.fetchall())[1]
    tracks = q("SELECT id, position, type_, title, duration, work, section FROM tracks "
               "WHERE release_id = %s ORDER BY sort_order")
    artists_by_track: dict = {}
    for a in q("""SELECT ta.track_id, ta.artist_id, ta.name, ta.anv, ta.role, ta.join_relation, ta.is_main
                    FROM track_artists ta JOIN tracks t ON t.id = ta.track_id
                   WHERE t.release_id = %s ORDER BY ta.id"""):
        artists_by_track.setdefault(a["track_id"], []).append(a)
    return {
        "id": r["id"],
        "title": r["title"] or "",
        "year": r["year"] or 0,
        "released": r["released"] or "",
        "country": r["country"] or "",
        "notes": r["notes"],
        "master_id": r["master_id"],
        "data_quality": r["data_quality"] or "",
        "uri": r["discogs_uri"],
        "community": {"have": r["community_have"], "want": r["community_want"],
                      "rating": {"average": r["rating_average"]}},
        "artists": [_artista(a) for a in q(
            "SELECT artist_id, name, anv, role, join_relation FROM release_artists WHERE release_id = %s ORDER BY position")],
        "extraartists": [_artista(a) for a in q(
            "SELECT artist_id, name, anv, role, tracks FROM extraartists WHERE release_id = %s ORDER BY id")],
        "labels": [{"name": l["name"] or "", "catno": l["catno"] or ""} for l in q(
            "SELECT name, catno FROM release_labels WHERE release_id = %s ORDER BY id")],
        "formats": [{"name": f["name"] or "", "qty": f["qty"] or "1", "text": f["text"] or "",
                     "descriptions": f["descriptions"] or []} for f in q(
            "SELECT name, qty, text, descriptions FROM formats WHERE release_id = %s ORDER BY id")],
        "genres": _discogs_order([g["genre"] for g in q("SELECT genre FROM genres WHERE release_id = %s")],
                                 r["raw_genres"]),
        "styles": _discogs_order([s["style"] for s in q("SELECT style FROM styles WHERE release_id = %s")],
                                 r["raw_styles"]),
        "companies": [{"name": e["name"] or "", "entity_type_name": e["entity_type_name"] or ""} for e in q(
            "SELECT name, entity_type_name FROM companies WHERE release_id = %s ORDER BY id")],
        "identifiers": [{"type": i["type"] or "", "description": i["description"] or "", "value": i["value"] or ""}
                        for i in q("SELECT type, value, description FROM identifiers WHERE release_id = %s ORDER BY id")],
        "tracklist": _tracklist(tracks, artists_by_track),
    }


def _nodes_by_track_id(rel: dict) -> dict:
    out = {}
    for t in rel["tracklist"]:
        out[t["_track_id"]] = t
        for s in t.get("sub_tracks") or []:
            out[s["_track_id"]] = s
    return out


def _item_from_copy(copy: dict) -> dict:
    """Uma cópia (collection_items) no formato de item da coleção do Discogs."""
    date_added = copy["date_added"].astimezone(_FUSO_DISCOGS).isoformat() if copy["date_added"] else ""
    return {
        "id": copy["release_id"],
        "instance_id": copy["instance_id"],
        "folder_id": copy["folder_id"],
        "date_added": date_added,
        "rating": copy["user_rating"],
        "notes": [{"field_id": fid, "value": copy[col]} for fid, (_, col) in CAMPOS_USUARIO.items() if copy[col]],
        "basic_information": {},
    }


def render(conn, release_ids: list[int] | None = None) -> list[dict]:
    """Todas as linhas da planilha (uma por faixa, por cópia), remontadas do
    banco. Cada linha tem as colunas de COLUNAS e as chaves internas
    _release_id, _instance_id e _track_id."""
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        c.execute(
            """SELECT ci.*, r.original_year, r.master_id FROM collection_items ci
                 JOIN releases r ON r.id = ci.release_id
                WHERE %(ids)s::int[] IS NULL OR ci.release_id = ANY(%(ids)s)
                ORDER BY ci.release_id, ci.date_added, ci.instance_id""",
            {"ids": release_ids},
        )
        copies = c.fetchall()
        rows, cache = [], {}
        for copy in copies:
            rid = copy["release_id"]
            if rid not in cache:
                cache[rid] = release_from_db(c, rid)
            # o script só mostra ano_original de álbum com master no Discogs;
            # aqui também quando o usuário preencheu (correção) num álbum sem master
            has_year = copy["master_id"] or copy["original_year"]
            master = {"year": copy["original_year"] or ""} if has_year else None
            pastas = {copy["folder_id"]: copy["folder_name"]} if copy["folder_name"] else {}
            nodes = _nodes_by_track_id(cache[rid])
            linhas = linhas_do_disco(_item_from_copy(copy), cache[rid], master, pastas, NOMES_CAMPOS)
            # o script devolve uma linha por faixa de achatar_faixas(), na mesma ordem
            for linha, faixa in zip(linhas, achatar_faixas(cache[rid]["tracklist"])):
                linha["_track_id"] = faixa.get("_track_id")
            for linha in linhas:
                linha["_release_id"], linha["_instance_id"] = rid, copy["instance_id"]
                # obra/seção vêm das colunas da faixa (iguais às do script,
                # salvo correção do usuário, que tem que aparecer)
                node = nodes.get(linha.get("_track_id"))
                if node:
                    linha["obra"], linha["secao"] = node["_work"], node["_section"]
                rows.append(linha)
    return rows


def render_discogs_original(conn, release_id: int) -> dict:
    """As linhas que o script geraria direto do Discogs para este álbum (do
    JSON original guardado em releases.raw_json, sem as correções), por
    (instance_id, faixa_n). Usado pra reconhecer uma planilha baixada do
    Discogs, que não tem as correções do usuário."""
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        c.execute(
            """SELECT raw_json, master_id, original_year,
                      EXISTS (SELECT 1 FROM corrections WHERE entity = 'release' AND entity_id = r.id
                                 AND field = 'original_year') AS year_corrected
                 FROM releases r WHERE id = %s""",
            (release_id,),
        )
        row = c.fetchone()
        if not row or not row["raw_json"]:
            return {}
        # ano do master, como o script com --ano-original (se o ano original
        # foi corrigido, o do Discogs não está guardado: fica de fora)
        master = ({"year": row["original_year"] or ""}
                  if row["master_id"] and not row["year_corrected"] else None)
        c.execute("SELECT * FROM collection_items WHERE release_id = %s", (release_id,))
        copies = c.fetchall()
    out = {}
    for copy in copies:
        pastas = {copy["folder_id"]: copy["folder_name"]} if copy["folder_name"] else {}
        for linha in linhas_do_disco(_item_from_copy(copy), row["raw_json"], master, pastas, NOMES_CAMPOS):
            out[(copy["instance_id"], str(linha.get("faixa_n") or ""))] = linha
    return out
