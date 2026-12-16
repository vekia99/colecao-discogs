"""Correções manuais sobre os dados do Discogs (tabela `corrections`,
backend/db/007_corrections.sql).

Fluxo:
  - Quem corrige (tela de edição do app, carga da planilha CSV) chama
    `save()` pra registrar o valor e `apply_release()`/`apply_copy()` pra
    gravá-lo nas tabelas.
  - O importador do Discogs, depois de regravar um release com os dados de
    lá, chama `apply_release()`/`apply_copy()` de novo — é isso que faz a
    correção sobreviver a um `--refresh`.

As tabelas do Discogs guardam sempre o valor efetivo (Discogs + correção),
então nenhuma consulta da API precisa saber que correções existem.

Também mora aqui o código que grava cada campo "composto" de um release
(artistas, participantes, selos, formatos, gêneros, estilos, capa), usado
tanto pela tela de edição (backend/app/routers/editor.py) quanto pela
aplicação de correções — uma única implementação pros dois.

Funciona com qualquer cursor psycopg2 (tupla ou dict): abre um cursor
próprio de dicionário na mesma conexão/transação de quem chamou.
"""

from __future__ import annotations

from psycopg2.extras import Json, RealDictCursor

# campo -> coluna da tabela de destino, por entidade
RELEASE_COLUMNS = {
    "title": "title",
    "year": "year",
    "original_year": "original_year",
    "country": "country",
    "released": "released",
    "notes": "notes",
}
RELEASE_LIST_FIELDS = (
    "genres", "styles", "artists", "extraartists", "labels", "formats", "cover_url", "companies", "identifiers",
)
TRACK_COLUMNS = {
    "title": "title", "duration": "duration", "position": "position", "section": "section", "work": "work",
}
# créditos ("credits") e artista principal ("artists") da faixa: listas,
# gravadas em track_artists (is_main = false / true)
TRACK_LIST_FIELDS = ("credits", "artists")
COPY_COLUMNS = {
    "notes": "notes", "media_condition": "media_condition", "sleeve_condition": "sleeve_condition",
    "folder_name": "folder_name", "date_added": "date_added", "user_rating": "user_rating",
}

FIELDS = {
    "release": set(RELEASE_COLUMNS) | set(RELEASE_LIST_FIELDS),
    "track": set(TRACK_COLUMNS) | set(TRACK_LIST_FIELDS),
    "copy": set(COPY_COLUMNS),
}


def _dict_cursor(cur):
    return cur.connection.cursor(cursor_factory=RealDictCursor)


def _clean(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


# --- registro --------------------------------------------------------------


def save(cur, entity: str, entity_id: int, field: str, value, source: str = "editor"):
    """Registra (ou substitui) a correção de um campo. Não grava nas tabelas
    do Discogs — pra isso chame apply_release()/apply_copy() em seguida."""
    if field not in FIELDS[entity]:
        raise ValueError(f"Campo '{field}' não pode ser corrigido em '{entity}'.")
    with _dict_cursor(cur) as c:
        c.execute(
            """
            INSERT INTO corrections (entity, entity_id, field, value, source)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (entity, entity_id, field) DO UPDATE SET
                value = EXCLUDED.value, source = EXCLUDED.source, updated_at = now()
            """,
            (entity, entity_id, field, Json(value), source),
        )


def list_for_release(cur, release_id: int) -> list[dict]:
    """Todas as correções de um álbum: do próprio release, das faixas e das
    cópias dele (pra mostrar/conferir o que foi corrigido)."""
    with _dict_cursor(cur) as c:
        c.execute(
            """
            SELECT entity, entity_id, field, value, source, updated_at FROM corrections
             WHERE (entity = 'release' AND entity_id = %(r)s)
                OR (entity = 'track' AND entity_id IN (SELECT id FROM tracks WHERE release_id = %(r)s))
                OR (entity = 'copy' AND entity_id IN (SELECT instance_id FROM collection_items WHERE release_id = %(r)s))
             ORDER BY entity, entity_id, field
            """,
            {"r": release_id},
        )
        return c.fetchall()


# --- aplicação ---------------------------------------------------------------


def apply_release(cur, release_id: int):
    """Grava por cima dos dados do Discogs as correções do release e das
    faixas dele. Chamado pelo importador logo depois de regravar o release."""
    with _dict_cursor(cur) as c:
        c.execute(
            "SELECT field, value FROM corrections WHERE entity = 'release' AND entity_id = %s",
            (release_id,),
        )
        for row in c.fetchall():
            field, value = row["field"], row["value"]
            if field in RELEASE_COLUMNS:
                c.execute(
                    f"UPDATE releases SET {RELEASE_COLUMNS[field]} = %s WHERE id = %s",
                    (value, release_id),
                )
            else:
                WRITERS[field](c, release_id, value)

        c.execute(
            """SELECT co.entity_id, co.field, co.value FROM corrections co
                 JOIN tracks t ON t.id = co.entity_id AND t.release_id = %s
                WHERE co.entity = 'track'""",
            (release_id,),
        )
        for row in c.fetchall():
            if row["field"] in TRACK_COLUMNS:
                c.execute(
                    f"UPDATE tracks SET {TRACK_COLUMNS[row['field']]} = %s WHERE id = %s",
                    (row["value"], row["entity_id"]),
                )
            else:
                write_track_artists(c, row["entity_id"], row["value"], is_main=row["field"] == "artists")


def apply_copy(cur, instance_id: int):
    """Grava as correções de uma cópia física (ex.: notas) por cima do que
    veio do Discogs. Chamado pelo importador depois de regravar a cópia."""
    with _dict_cursor(cur) as c:
        c.execute(
            "SELECT field, value FROM corrections WHERE entity = 'copy' AND entity_id = %s",
            (instance_id,),
        )
        for row in c.fetchall():
            c.execute(
                f"UPDATE collection_items SET {COPY_COLUMNS[row['field']]} = %s WHERE instance_id = %s",
                (row["value"], instance_id),
            )


# --- gravação dos campos compostos de um release ------------------------------
# Cada writer substitui o campo inteiro (apaga e recria as linhas daquele
# release), mesma estratégia do importador para as tabelas descritivas.


def next_negative_id(c, table: str, column: str = "id") -> int:
    """Próximo id manual: sempre negativo, pra nunca colidir com id do Discogs."""
    c.execute(f"SELECT LEAST(COALESCE(MIN({column}), 0), 0) - 1 AS next_id FROM {table}")
    return c.fetchone()["next_id"]


def resolve_artist(c, artist_id: int | None, name: str) -> int:
    """Mantém o artist_id informado (artista já existente); senão procura
    pelo nome exato (sem diferenciar maiúscula); senão cria um artista
    manual com id negativo."""
    if artist_id is not None:
        c.execute("SELECT id FROM artists WHERE id = %s", (artist_id,))
        if c.fetchone():
            return artist_id
    c.execute("SELECT id FROM artists WHERE lower(name) = lower(%s) ORDER BY id DESC LIMIT 1", (name,))
    row = c.fetchone()
    if row:
        return row["id"]
    new_id = next_negative_id(c, "artists")
    c.execute("INSERT INTO artists (id, name) VALUES (%s, %s)", (new_id, name))
    return new_id


def write_artists(c, release_id: int, artists: list[dict]):
    c.execute("DELETE FROM release_artists WHERE release_id = %s", (release_id,))
    for pos, a in enumerate(x for x in artists if (x.get("name") or "").strip()):
        name = a["name"].strip()
        c.execute(
            """INSERT INTO release_artists (release_id, artist_id, name, anv, role, join_relation, position)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (release_id, resolve_artist(c, a.get("artist_id"), name), name, _clean(a.get("anv")),
             _clean(a.get("role")), _clean(a.get("join_relation")), pos),
        )


def write_extraartists(c, release_id: int, extraartists: list[dict]):
    c.execute("DELETE FROM extraartists WHERE release_id = %s", (release_id,))
    for a in extraartists:
        name = (a.get("name") or "").strip()
        if not name:
            continue
        c.execute(
            """INSERT INTO extraartists (release_id, artist_id, name, anv, role, tracks)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (release_id, resolve_artist(c, a.get("artist_id"), name), name, _clean(a.get("anv")),
             _clean(a.get("role")), _clean(a.get("tracks"))),
        )


def write_labels(c, release_id: int, labels: list[dict]):
    c.execute("DELETE FROM release_labels WHERE release_id = %s", (release_id,))
    for l in labels:
        name = (l.get("name") or "").strip()
        if not name:
            continue
        c.execute("SELECT id FROM labels WHERE lower(name) = lower(%s) ORDER BY id DESC LIMIT 1", (name,))
        row = c.fetchone()
        c.execute(
            "INSERT INTO release_labels (release_id, label_id, name, catno) VALUES (%s,%s,%s,%s)",
            (release_id, row["id"] if row else None, name, _clean(l.get("catno"))),
        )


def write_formats(c, release_id: int, formats: list[dict]):
    c.execute("DELETE FROM formats WHERE release_id = %s", (release_id,))
    for f in formats:
        name = (f.get("name") or "").strip()
        if not name:
            continue
        descriptions = [d.strip() for d in f.get("descriptions") or [] if d.strip()]
        c.execute(
            "INSERT INTO formats (release_id, name, qty, text, descriptions) VALUES (%s,%s,%s,%s,%s)",
            (release_id, name, _clean(f.get("qty")), _clean(f.get("text")), descriptions),
        )


def write_genres(c, release_id: int, genres: list[str]):
    c.execute("DELETE FROM genres WHERE release_id = %s", (release_id,))
    for g in sorted({g.strip() for g in genres if g.strip()}):
        c.execute("INSERT INTO genres (release_id, genre) VALUES (%s,%s)", (release_id, g))


def write_styles(c, release_id: int, styles: list[str]):
    c.execute("DELETE FROM styles WHERE release_id = %s", (release_id,))
    for s in sorted({s.strip() for s in styles if s.strip()}):
        c.execute("INSERT INTO styles (release_id, style) VALUES (%s,%s)", (release_id, s))


def write_cover(c, release_id: int, cover_url: str | None):
    """Só mexe em `images` se a capa principal mudou — assim editar outro
    campo não descarta as imagens secundárias que vieram do Discogs."""
    cover_url = _clean(cover_url)
    c.execute(
        "SELECT uri FROM images WHERE release_id = %s ORDER BY type = 'primary' DESC, id LIMIT 1",
        (release_id,),
    )
    row = c.fetchone()
    if cover_url == (row["uri"] if row else None):
        return
    c.execute("DELETE FROM images WHERE release_id = %s", (release_id,))
    if cover_url:
        c.execute(
            "INSERT INTO images (release_id, type, uri, uri150) VALUES (%s, 'primary', %s, %s)",
            (release_id, cover_url, cover_url),
        )


def write_companies(c, release_id: int, companies: list[dict]):
    """Empresas do disco (fabricante, distribuidora...): {name, entity_type_name}."""
    c.execute("DELETE FROM companies WHERE release_id = %s", (release_id,))
    for co in companies:
        if (co.get("name") or "").strip():
            c.execute(
                "INSERT INTO companies (release_id, name, entity_type_name) VALUES (%s,%s,%s)",
                (release_id, co["name"].strip(), _clean(co.get("entity_type_name"))),
            )


def write_identifiers(c, release_id: int, identifiers: list[dict]):
    """Identificadores (código de barras, matriz...): {type, description, value}."""
    c.execute("DELETE FROM identifiers WHERE release_id = %s", (release_id,))
    for i in identifiers:
        if (i.get("value") or "").strip() or (i.get("type") or "").strip():
            c.execute(
                "INSERT INTO identifiers (release_id, type, value, description) VALUES (%s,%s,%s,%s)",
                (release_id, _clean(i.get("type")), (i.get("value") or "").strip(), _clean(i.get("description"))),
            )


def write_track_artists(c, track_id: int, artists: list[dict], is_main: bool):
    """Créditos (is_main = false: {name, role}) ou artista principal
    (is_main = true: {name, join_relation}) de UMA faixa — substitui só a
    parte indicada, a outra fica como está."""
    c.execute("DELETE FROM track_artists WHERE track_id = %s AND is_main = %s", (track_id, is_main))
    for a in artists:
        name = (a.get("name") or "").strip()
        if not name:
            continue
        c.execute(
            """INSERT INTO track_artists (track_id, artist_id, name, anv, role, join_relation, is_main)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (track_id, resolve_artist(c, a.get("artist_id"), name), name, _clean(a.get("anv")),
             _clean(a.get("role")), _clean(a.get("join_relation")), is_main),
        )


WRITERS = {
    "artists": write_artists,
    "extraartists": write_extraartists,
    "labels": write_labels,
    "formats": write_formats,
    "genres": write_genres,
    "styles": write_styles,
    "cover_url": write_cover,
    "companies": write_companies,
    "identifiers": write_identifiers,
}
