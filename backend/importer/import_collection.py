"""Baixa a coleção do Discogs do usuário configurado e grava tudo no Postgres.

Uso:
    python backend/importer/import_collection.py

Requer DISCOGS_TOKEN, DISCOGS_USERNAME e DATABASE_URL em .env (ver .env.example).

Importante: pode ser rodado quantas vezes for preciso para atualizar a
coleção (novos itens, preços/community stats, tracklist corrigida etc.) sem
perder o histórico de audição gravado em play_events — ver o comentário em
upsert_tracks() e em backend/db/002_listening_schema.sql.
"""

from __future__ import annotations

import argparse
import os
import sys

import requests

# permite rodar tanto como `python backend/importer/import_collection.py`
# quanto como módulo, resolvendo o import de backend/common/db.py
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dotenv import load_dotenv
from psycopg2.extras import Json, execute_batch, execute_values

from backend.common import corrections
from backend.common import db as dbmod
from backend.importer.discogs_client import DiscogsClient


# Gravação em lote: cada função abaixo manda uma lista inteira numa única
# ida e volta ao banco (execute_values/execute_batch), em vez de um comando
# por linha. Com o banco longe (ex.: um servidor na internet, ~100 ms por ida e
# volta), isso é a diferença entre ~45 s e ~2 s por álbum.

# tabelas puramente descritivas de um release: apagadas e recriadas a cada
# importação (ver clear_release_children)
CHILD_TABLES = (
    "release_artists", "extraartists", "release_labels", "companies",
    "genres", "styles", "formats", "identifiers", "images",
)


def _insert_many(cur, sql: str, rows: list[tuple]):
    if rows:
        execute_values(cur, sql, rows, page_size=1000)


def upsert_artists(cur, artists):
    """Artistas citados no release (principais, participantes, de faixa),
    numa gravação só. Sem id no Discogs (raro) = não grava."""
    by_id = {a.get("id"): a.get("name") for a in artists if a.get("id") is not None}
    _insert_many(
        cur,
        "INSERT INTO artists (id, name) VALUES %s ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name",
        sorted(by_id.items()),
    )


def upsert_labels(cur, labels):
    by_id = {l.get("id"): l.get("name") for l in labels if l.get("id") is not None}
    _insert_many(
        cur,
        "INSERT INTO labels (id, name) VALUES %s ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name",
        sorted(by_id.items()),
    )


def clear_release_children(cur, release_id):
    """Apaga as tabelas puramente descritivas de um release, pra serem
    recriadas. NÃO inclui `tracks`: essa tabela é atualizada linha a linha
    (ver upsert_tracks), porque tracks.id é referenciado pelo histórico de
    audição e não pode ser recriado a cada rodada."""
    cur.execute(
        "; ".join(f"DELETE FROM {table} WHERE release_id = %(r)s" for table in CHILD_TABLES),
        {"r": release_id},
    )


def flatten_tracklist(tracklist: list[dict]) -> list[dict]:
    """Achata o tracklist do Discogs numa lista de linhas de `tracks`.

    - "index" (ex.: uma sinfonia, um medley) agrupa sub-faixas
      (`sub_tracks`). Cada sub-faixa vira uma faixa própria, que pode ser
      marcada como tocada, com `work` = título do index. A linha do index
      continua existindo como cabeçalho (type_ = 'index', não tocável).
    - "heading" (ex.: "Disco 1", "Lado A") vira cabeçalho, e o título dele
      vai em `section` de cada faixa seguinte.
    """
    rows = []
    section = None
    for t in tracklist:
        kind = t.get("type_") or "track"
        if kind == "heading":
            section = (t.get("title") or "").strip() or None
            rows.append({**t, "type_": "heading", "section": None, "work": None})
            continue
        sub_tracks = t.get("sub_tracks") or []
        if sub_tracks:
            rows.append({**t, "type_": "index", "section": section, "work": None})
            for s in sub_tracks:
                rows.append({**s, "type_": s.get("type_") or "track", "section": section, "work": t.get("title")})
        else:
            rows.append({**t, "type_": kind, "section": section, "work": None})
    return rows


def _position_key(row: dict):
    position = (row.get("position") or "").strip()
    return (row["type_"], "position", position) if position else None


def _title_key(row: dict):
    return (row["type_"], "title", (row.get("title") or "").strip().lower())


def match_existing_tracks(existing: list[dict], new_rows: list[dict]) -> list[int | None]:
    """Para cada linha nova do tracklist, o `tracks.id` existente que
    corresponde a ela (ou None = faixa nova).

    Casa primeiro pela posição (A1, B2, 1-04...), que no Discogs é o lugar
    físico da faixa no disco e quase nunca muda; depois pelo título, pras
    linhas sem posição (cabeçalhos, index, CDs sem numeração). Com chave
    repetida, pareia na ordem do tracklist. Nunca casa por "n-ésima linha":
    quando o Discogs insere uma linha no meio (ex.: sub-faixas de um index
    passando a ser faixas), as seguintes mudam de ordem, e casar pela ordem
    penduraria o histórico de audição na faixa errada.
    """
    matched: list[int | None] = [None] * len(new_rows)
    free = sorted(existing, key=lambda e: e["sort_order"])
    for key_fn in (_position_key, _title_key):
        by_key: dict = {}
        for e in free:
            key = key_fn(e)
            if key is not None:
                by_key.setdefault(key, []).append(e)
        used = set()
        for i, row in enumerate(new_rows):
            if matched[i] is not None:
                continue
            key = key_fn(row)
            candidates = by_key.get(key) if key is not None else None
            if candidates:
                e = candidates.pop(0)
                matched[i] = e["id"]
                used.add(e["id"])
        free = [e for e in free if e["id"] not in used]
    return matched


def upsert_tracks(cur, release_id, tracklist):
    """Grava o tracklist do release preservando `tracks.id` das faixas que
    já existiam — é dele que depende o histórico em play_events e as
    correções manuais (tabela corrections).

    A correspondência entre faixa do Discogs e linha existente é feita por
    posição/título (match_existing_tracks); `sort_order` é só a ordem de
    exibição, regravada a cada importação.

    Faixas que saíram do tracklist são removidas — exceto se têm execuções
    registradas ou correção manual, caso em que ficam "órfãs" no fim da
    lista, pra não apagar histórico.
    """
    rows = flatten_tracklist(tracklist)

    cur.execute("SELECT id, position, type_, title, sort_order FROM tracks WHERE release_id = %s", (release_id,))
    existing = [
        {"id": r[0], "position": r[1], "type_": r[2] or "track", "title": r[3], "sort_order": r[4]}
        for r in cur.fetchall()
    ]
    matched = match_existing_tracks(existing, rows)

    # libera os valores de sort_order (UNIQUE por release) antes de regravar
    cur.execute("UPDATE tracks SET sort_order = -1 - sort_order WHERE release_id = %s", (release_id,))

    def values(t, order):
        return (t.get("position"), t["type_"], t.get("title"), t.get("duration"), t["section"], t["work"], order)

    updates = [(*values(t, order), track_id) for order, (t, track_id) in enumerate(zip(rows, matched)) if track_id]
    if updates:
        execute_batch(
            cur,
            """UPDATE tracks SET position = %s, type_ = %s, title = %s, duration = %s,
                      section = %s, work = %s, sort_order = %s
                WHERE id = %s""",
            updates,
            page_size=1000,
        )
    inserts = [(*values(t, order), release_id) for order, (t, track_id) in enumerate(zip(rows, matched)) if not track_id]
    if inserts:
        created = execute_values(
            cur,
            """INSERT INTO tracks (position, type_, title, duration, section, work, sort_order, release_id)
               VALUES %s RETURNING sort_order, id""",
            inserts,
            page_size=1000,
            fetch=True,
        )
        new_ids = dict(created)
        matched = [track_id or new_ids[order] for order, track_id in enumerate(matched)]

    # créditos (extraartists) e artista principal (artists) de cada faixa
    if matched:
        cur.execute("DELETE FROM track_artists WHERE track_id = ANY(%s)", (matched,))
    _insert_many(
        cur,
        "INSERT INTO track_artists (track_id, artist_id, name, anv, role, join_relation, is_main) VALUES %s",
        [
            (track_id, a.get("id"), a.get("name"), a.get("anv") or None, a.get("role") or None,
             a.get("join") or None, is_main)
            for t, track_id in zip(rows, matched)
            for key, is_main in (("extraartists", False), ("artists", True))
            for a in t.get(key, [])
        ],
    )

    matched_ids = set(matched)
    leftover = [e for e in sorted(existing, key=lambda e: e["sort_order"]) if e["id"] not in matched_ids]
    if not leftover:
        return
    cur.execute(
        """SELECT id FROM unnest(%s::int[]) AS l(id)
            WHERE EXISTS (SELECT 1 FROM play_events WHERE track_id = l.id)
               OR EXISTS (SELECT 1 FROM corrections WHERE entity = 'track' AND entity_id = l.id)""",
        ([e["id"] for e in leftover],),
    )
    protected = {r[0] for r in cur.fetchall()}
    kept = [e["id"] for e in leftover if e["id"] in protected]
    removed = [e["id"] for e in leftover if e["id"] not in protected]
    if removed:
        cur.execute("DELETE FROM tracks WHERE id = ANY(%s)", (removed,))
    if kept:
        execute_batch(
            cur,
            "UPDATE tracks SET sort_order = %s WHERE id = %s",
            [(len(rows) + i, track_id) for i, track_id in enumerate(kept)],
        )
        print(f"  aviso: release {release_id} tem {len(kept)} faixa(s) removida(s) do Discogs "
              f"mas mantida(s) por ter histórico de audição ou correção manual.")


COPY_COLUMNS = ("folder_id", "date_added", "user_rating", "folder_name", "media_condition", "sleeve_condition", "notes")


def upsert_collection_items(cur, items: list[dict]):
    """Uma linha por cópia física na coleção — não deduplicada por release_id.
    `items`: dicts com instance_id, release_id e as colunas de COPY_COLUMNS.
    Correções manuais das cópias (ex.: notas) são reaplicadas por cima."""
    if not items:
        return
    columns = ("instance_id", "release_id") + COPY_COLUMNS
    _insert_many(
        cur,
        f"""INSERT INTO collection_items ({", ".join(columns)}) VALUES %s
            ON CONFLICT (instance_id) DO UPDATE SET
            {", ".join(f"{c} = EXCLUDED.{c}" for c in columns[1:])}""",
        [tuple(item.get(c) for c in columns) for item in items],
    )
    cur.execute(
        "SELECT DISTINCT entity_id FROM corrections WHERE entity = 'copy' AND entity_id = ANY(%s)",
        ([item["instance_id"] for item in items],),
    )
    for (instance_id,) in cur.fetchall():
        corrections.apply_copy(cur, instance_id)


def upsert_collection_item(cur, instance_id, release_id, folder_id, date_added, user_rating,
                           folder_name=None, media_condition=None, sleeve_condition=None, notes=None):
    """Uma cópia só — atalho pra upsert_collection_items()."""
    upsert_collection_items(cur, [dict(
        instance_id=instance_id, release_id=release_id, folder_id=folder_id, date_added=date_added,
        user_rating=user_rating, folder_name=folder_name, media_condition=media_condition,
        sleeve_condition=sleeve_condition, notes=notes,
    )])


def import_release(cur, release: dict, original_year: int | None = None):
    """Grava um release completo (formato de `GET /releases/{id}` do
    Discogs) e reaplica por cima as correções manuais dele.
    `original_year` é o ano do master (lançamento original), buscado à parte
    por main() — o endpoint de release não traz esse dado."""
    rid = release["id"]
    community = release.get("community") or {}
    rating = community.get("rating") or {}

    cur.execute(
        """
        INSERT INTO releases (
            id, master_id, master_url, title, year, original_year, country, released, released_formatted,
            notes, data_quality, status, discogs_uri, resource_url,
            community_have, community_want, rating_average, rating_count,
            raw_json, fetched_at
        ) VALUES (
            %s,%s,%s,%s,%s,%s,%s,%s,%s,
            %s,%s,%s,%s,%s,
            %s,%s,%s,%s,
            %s, now()
        )
        ON CONFLICT (id) DO UPDATE SET
            master_id = EXCLUDED.master_id,
            master_url = EXCLUDED.master_url,
            title = EXCLUDED.title,
            year = EXCLUDED.year,
            original_year = EXCLUDED.original_year,
            country = EXCLUDED.country,
            released = EXCLUDED.released,
            released_formatted = EXCLUDED.released_formatted,
            notes = EXCLUDED.notes,
            data_quality = EXCLUDED.data_quality,
            status = EXCLUDED.status,
            discogs_uri = EXCLUDED.discogs_uri,
            resource_url = EXCLUDED.resource_url,
            community_have = EXCLUDED.community_have,
            community_want = EXCLUDED.community_want,
            rating_average = EXCLUDED.rating_average,
            rating_count = EXCLUDED.rating_count,
            raw_json = EXCLUDED.raw_json,
            fetched_at = now()
        """,
        (
            rid,
            release.get("master_id"),
            release.get("master_url"),
            release.get("title"),
            release.get("year"),
            original_year,
            release.get("country"),
            release.get("released"),
            release.get("released_formatted"),
            release.get("notes"),
            release.get("data_quality"),
            release.get("status"),
            release.get("uri"),
            release.get("resource_url"),
            community.get("have"),
            community.get("want"),
            rating.get("average"),
            rating.get("count"),
            Json(release),
        ),
    )

    clear_release_children(cur, rid)

    # todos os artistas e selos citados, numa gravação só, antes das tabelas
    # que os referenciam por FK
    track_rows = flatten_tracklist(release.get("tracklist", []))
    upsert_artists(cur, [
        *release.get("artists", []),
        *release.get("extraartists", []),
        *(a for t in track_rows for key in ("extraartists", "artists") for a in t.get(key, [])),
    ])
    upsert_labels(cur, release.get("labels", []))

    _insert_many(
        cur,
        "INSERT INTO release_artists (release_id, artist_id, name, anv, role, join_relation, position) VALUES %s",
        [(rid, a.get("id"), a.get("name"), a.get("anv"), a.get("role"), a.get("join"), pos)
         for pos, a in enumerate(release.get("artists", []))],
    )
    _insert_many(
        cur,
        "INSERT INTO extraartists (release_id, artist_id, name, anv, role, tracks) VALUES %s",
        [(rid, a.get("id"), a.get("name"), a.get("anv") or None, a.get("role"), a.get("tracks"))
         for a in release.get("extraartists", [])],
    )
    _insert_many(
        cur,
        "INSERT INTO release_labels (release_id, label_id, name, catno) VALUES %s",
        [(rid, l.get("id"), l.get("name"), l.get("catno")) for l in release.get("labels", [])],
    )
    _insert_many(
        cur,
        "INSERT INTO companies (release_id, name, catno, entity_type, entity_type_name) VALUES %s",
        [(rid, c.get("name"), c.get("catno"), c.get("entity_type"), c.get("entity_type_name"))
         for c in release.get("companies", [])],
    )
    _insert_many(
        cur,
        "INSERT INTO genres (release_id, genre) VALUES %s ON CONFLICT DO NOTHING",
        [(rid, g) for g in dict.fromkeys(release.get("genres", []))],
    )
    _insert_many(
        cur,
        "INSERT INTO styles (release_id, style) VALUES %s ON CONFLICT DO NOTHING",
        [(rid, st) for st in dict.fromkeys(release.get("styles", []))],
    )
    _insert_many(
        cur,
        "INSERT INTO formats (release_id, name, qty, text, descriptions) VALUES %s",
        [(rid, f.get("name"), f.get("qty"), f.get("text"), f.get("descriptions", [])) for f in release.get("formats", [])],
    )
    _insert_many(
        cur,
        "INSERT INTO identifiers (release_id, type, value, description) VALUES %s",
        [(rid, i.get("type"), i.get("value"), i.get("description")) for i in release.get("identifiers", [])],
    )
    _insert_many(
        cur,
        "INSERT INTO images (release_id, type, uri, uri150, width, height) VALUES %s",
        [(rid, img.get("type"), img.get("uri"), img.get("uri150"), img.get("width"), img.get("height"))
         for img in release.get("images", [])],
    )

    upsert_tracks(cur, rid, release.get("tracklist", []))
    corrections.apply_release(cur, rid)


# campos de coleção do Discogs (por cópia) -> coluna de collection_items
COLLECTION_FIELDS = {"Media Condition": "media_condition", "Sleeve Condition": "sleeve_condition", "Notes": "notes"}


def collection_field_values(instance: dict, field_names: dict) -> dict:
    """Converte `instance["notes"]` do Discogs ([{"field_id": 1, "value":
    "Very Good (VG)"}, ...]) em {coluna de collection_items: valor}."""
    values = {}
    for note in instance.get("notes") or []:
        column = COLLECTION_FIELDS.get(field_names.get(note.get("field_id")))
        if column:
            values[column] = (note.get("value") or "").strip() or None
    return values


class MasterYears:
    """Ano do lançamento original (master) de cada release, com cache — um
    master costuma ser compartilhado por várias prensagens da coleção."""

    def __init__(self, client):
        self.client = client
        self.cache: dict = {}

    def of(self, release: dict) -> int | None:
        master_id = release.get("master_id")
        if not master_id:
            return None
        if master_id not in self.cache:
            try:
                self.cache[master_id] = self.client.get_master(master_id).get("year") or None
            except requests.HTTPError as exc:
                print(f"  aviso: master {master_id} indisponível ({exc}); ano original fica em branco.")
                self.cache[master_id] = None
        return self.cache[master_id]


def main(progress_callback=None):
    """`progress_callback(current, total)` é opcional — chamado a cada item
    da coleção processado. Usado pelo endpoint /api/admin/refresh-collection
    (backend/app/routers/admin.py) pra reportar progresso ao app; o uso por
    linha de comando (`python import_collection.py`) não passa nada aqui e
    segue funcionando igual."""
    load_dotenv()

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Reimporta também os releases que já estão no banco (por padrão eles são pulados).",
    )
    parser.add_argument(
        "--retomar-desde",
        metavar="DATA_HORA",
        help="Com --refresh: pula os releases já regravados a partir desse momento (releases.fetched_at), "
             "pra retomar uma atualização que caiu no meio sem recomeçar do zero. Ex.: '2026-10-10 12:40'.",
    )
    args = parser.parse_args()

    try:
        token = os.environ["DISCOGS_TOKEN"]
        username = os.environ["DISCOGS_USERNAME"]
    except KeyError as exc:
        sys.exit(f"Variável de ambiente faltando: {exc}. Copie .env.example para .env e preencha.")

    client = DiscogsClient(token)
    conn = dbmod.get_connection()

    dbmod.apply_schema(conn)

    with conn.cursor() as cur:
        cur.execute("SELECT id FROM releases")
        already_imported = {row[0] for row in cur.fetchall()}
        refreshed_since = set()
        if args.retomar_desde:
            cur.execute("SELECT id FROM releases WHERE fetched_at >= %s", (args.retomar_desde,))
            refreshed_since = {row[0] for row in cur.fetchall()}
            print(f"Retomando: {len(refreshed_since)} releases já regravados desde {args.retomar_desde} serão pulados.")
    if already_imported and not args.refresh:
        print(f"{len(already_imported)} releases já no banco (retomando — use --refresh para reimportar tudo).")

    print(f"Buscando coleção de '{username}'...")
    instances = list(client.get_collection_releases(username, folder_id=0))
    print(f"{len(instances)} itens na coleção (contando duplicatas de mesmo release).")
    folders = {f["id"]: f["name"] for f in client.get_collection_folders(username)}
    field_names = {f["id"]: f["name"] for f in client.get_collection_fields(username)}
    master_years = MasterYears(client)

    seen_releases = set()
    imported = 0
    skipped = 0
    with conn.cursor() as cur:
        for i, inst in enumerate(instances, 1):
            if progress_callback:
                progress_callback(i, len(instances))
            basic = inst["basic_information"]
            release_id = basic["id"]

            # a linha em `releases` precisa existir ANTES de gravar a instância
            # (collection_items.release_id tem FK pra releases.id)
            if release_id not in seen_releases:
                seen_releases.add(release_id)
                if release_id in refreshed_since:
                    skipped += 1
                elif args.refresh or release_id not in already_imported:
                    print(f"[{i}/{len(instances)}] Release {release_id} - {basic.get('title')!r}")
                    release = client.get_release(release_id)
                    import_release(cur, release, original_year=master_years.of(release))
                    imported += 1
                else:
                    skipped += 1
                already_imported.add(release_id)
            else:
                print(f"[{i}/{len(instances)}] Release {release_id} (cópia adicional, instance_id={inst.get('instance_id')})")

            # cada instância (cópia física) grava sua própria linha, mesmo
            # quando o release_id já apareceu antes nesta coleção
            upsert_collection_item(
                cur,
                instance_id=inst.get("instance_id"),
                release_id=release_id,
                folder_id=inst.get("folder_id"),
                date_added=inst.get("date_added"),
                user_rating=inst.get("rating"),
                folder_name=folders.get(inst.get("folder_id")),
                **collection_field_values(inst, field_names),
            )
            conn.commit()

    conn.close()
    print(f"Importação concluída: {imported} releases gravados/atualizados, {skipped} já existentes pulados, {len(instances)} cópias registradas em collection_items.")
    return {"imported": imported, "skipped": skipped, "copies": len(instances)}


if __name__ == "__main__":
    main()
