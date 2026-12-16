"""Cadastro/edição manual dos dados da coleção (tela "Editar dados" do app,
aberta pelo botão ✏️ da topbar).

Edita as mesmas tabelas que o importador do Discogs preenche
(001_discogs_schema.sql) — release, artistas principais, participantes
(extraartists), selos, formato, gêneros/estilos, capa e faixas. Tudo é
gravado numa única transação por "Salvar" (PUT do release inteiro): ou
grava tudo ou nada.

Regras importantes (ver CLAUDE.md, seção "Tela de cadastro/edição"):

- Histórico de audição é intocável. Faixas são atualizadas por `tracks.id`
  (nunca apagadas e recriadas), e uma faixa ou álbum com `play_events` não
  pode ser excluído — a API devolve 409 em vez de apagar (o banco também
  recusaria: FK ON DELETE RESTRICT).
- Faixa nova entra sempre no fim (sort_order = maior + 1). Não existe
  reordenação: (release_id, sort_order) é a chave que o importador usa pra
  casar as faixas numa reimportação.
- Álbum criado à mão recebe id NEGATIVO (releases, artists e a cópia em
  collection_items) — o Discogs só usa ids positivos, então nunca colide e
  o importador nunca sobrescreve nem apaga esses registros.
- Edição de um álbum que veio do Discogs (id positivo) é registrada como
  correção manual (tabela `corrections`, backend/common/corrections.py):
  só os campos que de fato mudaram. O importador reaplica essas correções
  por cima dos dados do Discogs a cada atualização, então a edição
  sobrevive a um --refresh. Exceção: faixa do Discogs excluída aqui volta
  na próxima atualização (só a inclusão/edição de faixa é preservada).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.deps import get_cursor
from backend.app.utils.credits import attach_track_credits
from backend.app.utils.duration import duration_to_seconds
from backend.common import corrections
from backend.importer.discogs_colecao import nome_artista

router = APIRouter(prefix="/api/editor", tags=["editor"])


# --- payload -------------------------------------------------------------


class ArtistIn(BaseModel):
    artist_id: int | None = None
    name: str
    anv: str | None = None  # nome como aparece no disco (vem do Discogs; a tela só repassa)
    role: str | None = None
    join_relation: str | None = None


class ExtraArtistIn(BaseModel):
    artist_id: int | None = None
    name: str
    anv: str | None = None
    role: str | None = None
    tracks: str | None = None


class LabelIn(BaseModel):
    name: str
    catno: str | None = None


class FormatIn(BaseModel):
    name: str
    qty: str | None = None
    text: str | None = None
    descriptions: list[str] = Field(default_factory=list)


class CompanyIn(BaseModel):
    name: str
    entity_type_name: str | None = None  # ex.: "Pressed By", "Recorded At"


class IdentifierIn(BaseModel):
    type: str | None = None          # ex.: "Barcode", "Matrix / Runout"
    description: str | None = None   # ex.: "Side A"
    value: str = ""


class CopyIn(BaseModel):
    """Dados de uma cópia física (collection_items) — não do álbum."""
    instance_id: int
    folder_name: str | None = None
    media_condition: str | None = None
    sleeve_condition: str | None = None
    notes: str | None = None
    user_rating: int | None = None


class TrackIn(BaseModel):
    track_id: int | None = None  # None = faixa nova
    position: str | None = None
    type_: str = "track"
    title: str
    duration: str | None = None


class ReleaseIn(BaseModel):
    title: str
    year: int | None = None
    original_year: int | None = None
    country: str | None = None
    released: str | None = None
    notes: str | None = None
    cover_url: str | None = None
    artists: list[ArtistIn] = Field(default_factory=list)
    extraartists: list[ExtraArtistIn] = Field(default_factory=list)
    labels: list[LabelIn] = Field(default_factory=list)
    formats: list[FormatIn] = Field(default_factory=list)
    genres: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)
    companies: list[CompanyIn] = Field(default_factory=list)
    identifiers: list[IdentifierIn] = Field(default_factory=list)
    tracks: list[TrackIn] = Field(default_factory=list)
    copies: list[CopyIn] | None = None  # None = não mexe nas cópias


class TrackCreditIn(BaseModel):
    artist_id: int | None = None
    name: str
    anv: str | None = None
    role: str | None = None


class TrackArtistIn(BaseModel):
    artist_id: int | None = None
    name: str
    anv: str | None = None
    join_relation: str | None = None


class TrackEditIn(BaseModel):
    """Uma faixa inteira (janela "Editar faixa" do detalhe do álbum)."""
    position: str | None = None
    title: str
    duration: str | None = None
    section: str | None = None
    work: str | None = None
    artists: list[TrackArtistIn] = Field(default_factory=list)   # artista(s) da própria faixa
    credits: list[TrackCreditIn] = Field(default_factory=list)   # créditos próprios (inclui compositores)


# --- helpers -------------------------------------------------------------


def _clean(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


def _validate(body: ReleaseIn):
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="O título do álbum é obrigatório.")
    for t in body.tracks:
        if not t.title.strip():
            raise HTTPException(status_code=422, detail="Toda faixa precisa de título.")
        if _clean(t.duration) and duration_to_seconds(t.duration) is None:
            raise HTTPException(
                status_code=422,
                detail=f"Duração inválida na faixa '{t.title}': use o formato m:ss (ex.: 3:45).",
            )


def _write_release(cur, release_id: int, body: ReleaseIn):
    """Grava tudo do release (já existente em `releases`) a partir do payload.
    Tabelas descritivas são apagadas e recriadas (mesma estratégia do
    importador); `tracks` é atualizada por id, nunca recriada."""
    cur.execute(
        """UPDATE releases SET title = %s, year = %s, original_year = %s, country = %s, released = %s, notes = %s
            WHERE id = %s""",
        (body.title.strip(), body.year, body.original_year, _clean(body.country), _clean(body.released),
         _clean(body.notes), release_id),
    )
    data = body.model_dump()
    for field in EDITOR_RELEASE_FIELDS:
        if field in corrections.WRITERS:
            corrections.WRITERS[field](cur, release_id, data[field])
    _write_tracks(cur, release_id, body.tracks)
    for copy in body.copies or []:
        cur.execute(
            f"""UPDATE collection_items SET {", ".join(f"{f} = %s" for f in EDITOR_COPY_FIELDS)}
                 WHERE instance_id = %s AND release_id = %s""",
            (*(_clean(getattr(copy, f)) if f != "user_rating" else copy.user_rating for f in EDITOR_COPY_FIELDS),
             copy.instance_id, release_id),
        )


# campos que a tela de edição mostra — só eles são comparados ao salvar
EDITOR_RELEASE_FIELDS = (
    "title", "year", "original_year", "country", "released", "notes", "cover_url",
    "artists", "extraartists", "labels", "formats", "genres", "styles", "companies", "identifiers",
)
EDITOR_TRACK_FIELDS = ("title", "duration", "position")
EDITOR_COPY_FIELDS = ("folder_name", "media_condition", "sleeve_condition", "notes", "user_rating")
# janela "Editar faixa": tudo da faixa
TRACK_EDIT_FIELDS = ("position", "title", "duration", "section", "work", "artists", "credits")


def _blank_as_none(value):
    """"" e None são o mesmo "vazio" (o Discogs grava "", a tela grava None) —
    sem isso, salvar sem mexer em nada geraria correções falsas."""
    if isinstance(value, dict):
        return {k: _blank_as_none(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_blank_as_none(v) for v in value]
    return None if value == "" else value


def _record_corrections(cur, release_id: int, before: dict, after: dict):
    """Registra como correção manual cada campo que mudou nesta edição
    (comparando o álbum relido do banco antes e depois de gravar — assim a
    comparação já usa os valores normalizados, sem espaço sobrando etc.)."""
    for field in EDITOR_RELEASE_FIELDS:
        if _blank_as_none(before[field]) != _blank_as_none(after[field]):
            corrections.save(cur, "release", release_id, field, after[field])

    old_copies = {c["instance_id"]: c for c in before["copies"]}
    for c in after["copies"]:
        old = old_copies.get(c["instance_id"], {})
        for field in EDITOR_COPY_FIELDS:
            if c["instance_id"] > 0 and _blank_as_none(old.get(field)) != _blank_as_none(c[field]):
                corrections.save(cur, "copy", c["instance_id"], field, c[field])

    old_tracks = {t["track_id"]: t for t in before["tracks"]}
    for t in after["tracks"]:
        old = old_tracks.get(t["track_id"], {})  # faixa nova: registra todos os campos
        for field in EDITOR_TRACK_FIELDS:
            if field not in old or _blank_as_none(old[field]) != _blank_as_none(t[field]):
                corrections.save(cur, "track", t["track_id"], field, t[field])


def _write_tracks(cur, release_id: int, tracks: list[TrackIn]):
    cur.execute("SELECT id, title FROM tracks WHERE release_id = %s", (release_id,))
    existing = {r["id"]: r["title"] for r in cur.fetchall()}

    kept_ids = {t.track_id for t in tracks if t.track_id is not None}
    unknown = kept_ids - existing.keys()
    if unknown:
        raise HTTPException(status_code=400, detail=f"Faixa(s) {sorted(unknown)} não pertencem a este álbum.")

    removed = [tid for tid in existing if tid not in kept_ids]
    if removed:
        cur.execute(
            "SELECT DISTINCT track_id FROM play_events WHERE track_id = ANY(%s)",
            (removed,),
        )
        with_history = [r["track_id"] for r in cur.fetchall()]
        if with_history:
            titles = ", ".join(f"'{existing[t]}'" for t in with_history)
            raise HTTPException(
                status_code=409,
                detail=f"Não é possível excluir faixa com execuções registradas ({titles}) — o histórico de audição é preservado.",
            )
        cur.execute("DELETE FROM tracks WHERE id = ANY(%s)", (removed,))

    cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS max_order FROM tracks WHERE release_id = %s", (release_id,))
    next_order = cur.fetchone()["max_order"] + 1

    for t in tracks:
        values = (_clean(t.position), t.type_ or "track", t.title.strip(), _clean(t.duration))
        if t.track_id is not None:
            cur.execute(
                "UPDATE tracks SET position = %s, type_ = %s, title = %s, duration = %s WHERE id = %s",
                (*values, t.track_id),
            )
        else:
            cur.execute(
                """INSERT INTO tracks (position, type_, title, duration, release_id, sort_order)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (*values, release_id, next_order),
            )
            next_order += 1


# --- endpoints -----------------------------------------------------------


@router.get("/options")
def editor_options():
    """Sugestões pros campos de texto livre (datalist no celular): formatos,
    gêneros, estilos e funções de participante já usados na coleção."""
    with get_cursor() as cur:
        cur.execute("SELECT DISTINCT name FROM formats WHERE name IS NOT NULL ORDER BY name")
        formats = [r["name"] for r in cur.fetchall()]
        cur.execute("SELECT DISTINCT genre FROM genres ORDER BY genre")
        genres = [r["genre"] for r in cur.fetchall()]
        cur.execute("SELECT DISTINCT style FROM styles ORDER BY style")
        styles = [r["style"] for r in cur.fetchall()]
        cur.execute(
            """SELECT role FROM extraartists WHERE role IS NOT NULL
                GROUP BY role ORDER BY COUNT(*) DESC LIMIT 200"""
        )
        roles = [r["role"] for r in cur.fetchall()]
    return {"formats": formats, "genres": genres, "styles": styles, "roles": roles}


def _read_release(cur, release_id: int) -> dict | None:
    """O álbum inteiro no mesmo formato do payload de gravação (ReleaseIn)."""
    cur.execute(
        "SELECT id, title, year, original_year, country, released, notes FROM releases WHERE id = %s",
        (release_id,),
    )
    release = cur.fetchone()
    if not release:
        return None

    cur.execute(
        """SELECT artist_id, name, anv, role, join_relation FROM release_artists
            WHERE release_id = %s ORDER BY position""",
        (release_id,),
    )
    artists = cur.fetchall()
    cur.execute(
        "SELECT artist_id, name, anv, role, tracks FROM extraartists WHERE release_id = %s ORDER BY id",
        (release_id,),
    )
    extraartists = cur.fetchall()
    cur.execute("SELECT name, catno FROM release_labels WHERE release_id = %s ORDER BY id", (release_id,))
    labels = cur.fetchall()
    cur.execute(
        "SELECT name, qty, text, descriptions FROM formats WHERE release_id = %s ORDER BY id",
        (release_id,),
    )
    formats = [{**f, "descriptions": f["descriptions"] or []} for f in cur.fetchall()]
    cur.execute("SELECT genre FROM genres WHERE release_id = %s ORDER BY genre", (release_id,))
    genres = [r["genre"] for r in cur.fetchall()]
    cur.execute("SELECT style FROM styles WHERE release_id = %s ORDER BY style", (release_id,))
    styles = [r["style"] for r in cur.fetchall()]
    cur.execute(
        "SELECT uri FROM images WHERE release_id = %s ORDER BY type = 'primary' DESC, id LIMIT 1",
        (release_id,),
    )
    cover = cur.fetchone()
    cur.execute(
        """SELECT t.id AS track_id, t.position, t.type_, t.title, t.duration,
                  (SELECT COUNT(*) FROM play_events pe WHERE pe.track_id = t.id) AS play_count
             FROM tracks t WHERE t.release_id = %s ORDER BY t.sort_order""",
        (release_id,),
    )
    tracks = cur.fetchall()
    cur.execute("SELECT name, entity_type_name FROM companies WHERE release_id = %s ORDER BY id", (release_id,))
    companies = cur.fetchall()
    cur.execute("SELECT type, description, value FROM identifiers WHERE release_id = %s ORDER BY id", (release_id,))
    identifiers = cur.fetchall()
    cur.execute(
        f"""SELECT instance_id, {", ".join(EDITOR_COPY_FIELDS)} FROM collection_items
             WHERE release_id = %s ORDER BY date_added, instance_id""",
        (release_id,),
    )
    copies = cur.fetchall()
    with_corrections = corrections.list_for_release(cur, release_id)

    release["release_id"] = release.pop("id")
    return {
        **release,
        "manual": release_id < 0,
        "corrections_count": len(with_corrections),
        "companies": companies,
        "identifiers": identifiers,
        "copies": copies,
        "cover_url": cover["uri"] if cover else None,
        "artists": artists,
        "extraartists": extraartists,
        "labels": labels,
        "formats": formats,
        "genres": genres,
        "styles": styles,
        "tracks": tracks,
    }


@router.get("/releases/{release_id}")
def get_release(release_id: int):
    with get_cursor() as cur:
        release = _read_release(cur, release_id)
    if not release:
        raise HTTPException(status_code=404, detail="Álbum não encontrado")
    return release


@router.post("/releases")
def create_release(body: ReleaseIn):
    """Cadastra um álbum novo (que não veio do Discogs) com id negativo e uma
    cópia em collection_items, pra contar na coleção como qualquer outro."""
    _validate(body)
    with get_cursor(commit=True) as cur:
        release_id = corrections.next_negative_id(cur, "releases")
        cur.execute("INSERT INTO releases (id, title) VALUES (%s, %s)", (release_id, body.title.strip()))
        instance_id = corrections.next_negative_id(cur, "collection_items", "instance_id")
        cur.execute(
            "INSERT INTO collection_items (instance_id, release_id, date_added) VALUES (%s, %s, now())",
            (instance_id, release_id),
        )
        _write_release(cur, release_id, body)
    return {"release_id": release_id}


@router.put("/releases/{release_id}")
def update_release(release_id: int, body: ReleaseIn):
    """Grava o álbum inteiro. Se ele veio do Discogs, o que mudou vira
    correção manual — preservada nas próximas atualizações da coleção."""
    _validate(body)
    with get_cursor(commit=True) as cur:
        before = _read_release(cur, release_id)
        if not before:
            raise HTTPException(status_code=404, detail="Álbum não encontrado")
        _write_release(cur, release_id, body)
        if release_id > 0:  # álbum manual (id negativo) o importador nunca toca
            _record_corrections(cur, release_id, before, _read_release(cur, release_id))
    return {"release_id": release_id}


@router.delete("/releases/{release_id}")
def delete_release(release_id: int):
    """Exclui o álbum inteiro (CASCADE nas tabelas filhas) — recusado se
    houver qualquer execução registrada nele."""
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT 1 FROM releases WHERE id = %s", (release_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Álbum não encontrado")
        cur.execute("SELECT COUNT(*) AS n FROM play_events WHERE release_id = %s", (release_id,))
        if cur.fetchone()["n"]:
            raise HTTPException(
                status_code=409,
                detail="Este álbum tem execuções registradas — não pode ser excluído (o histórico de audição é preservado).",
            )
        cur.execute("DELETE FROM releases WHERE id = %s", (release_id,))
    return {"deleted": release_id}


# --- uma faixa (janela "Editar faixa" do detalhe do álbum) ------------------


def _read_track(cur, track_id: int) -> dict | None:
    """A faixa inteira, no formato de TrackEditIn, mais o que é só leitura:
    créditos herdados (da obra e do álbum, que se editam no álbum), artista
    do álbum (mostrado quando a faixa não tem artista próprio) e quais
    campos têm correção sua."""
    cur.execute(
        """SELECT t.id AS track_id, t.release_id, t.position, t.title, t.duration, t.section, t.work, t.type_,
                  (SELECT COUNT(*) FROM play_events pe WHERE pe.track_id = t.id) AS play_count
             FROM tracks t WHERE t.id = %s""",
        (track_id,),
    )
    track = cur.fetchone()
    if not track:
        return None
    cur.execute(
        """SELECT artist_id, name, anv, role, join_relation, is_main FROM track_artists
            WHERE track_id = %s ORDER BY id""",
        (track_id,),
    )
    rows = cur.fetchall()
    track["artists"] = [{k: r[k] for k in ("artist_id", "name", "anv", "join_relation")} for r in rows if r["is_main"]]
    track["credits"] = [{k: r[k] for k in ("artist_id", "name", "anv", "role")} for r in rows if not r["is_main"]]

    # herdados = o que a ficha da faixa mostra além dos créditos próprios
    # (mesma regra do detalhe do álbum, utils/credits.py)
    cur.execute(
        """SELECT t.id AS track_id, t.position, t.type_, t.work,
                  (SELECT json_agg(json_build_object('name', ta.name, 'anv', ta.anv, 'role', ta.role) ORDER BY ta.id)
                     FROM track_artists ta WHERE ta.track_id = t.id AND NOT ta.is_main) AS credits
             FROM tracks t WHERE t.release_id = %s ORDER BY t.sort_order""",
        (track["release_id"],),
    )
    all_tracks = cur.fetchall()
    cur.execute("SELECT name, anv, role, tracks FROM extraartists WHERE release_id = %s ORDER BY id",
                (track["release_id"],))
    participants = cur.fetchall()
    attach_track_credits(all_tracks, participants)
    full = next((t["credits"] or [] for t in all_tracks if t["track_id"] == track_id), [])
    own = {(nome_artista(c), c["role"]) for c in track["credits"]}
    track["inherited"] = [c for c in full if (c["name"], c["role"]) not in own]

    cur.execute("SELECT string_agg(name, ', ' ORDER BY position) AS a FROM release_artists WHERE release_id = %s",
                (track["release_id"],))
    track["album_artist"] = cur.fetchone()["a"]
    cur.execute("SELECT field FROM corrections WHERE entity = 'track' AND entity_id = %s ORDER BY field", (track_id,))
    track["corrected_fields"] = [r["field"] for r in cur.fetchall()]
    track["manual"] = track["release_id"] < 0
    return track


@router.get("/tracks/{track_id}")
def get_track(track_id: int):
    with get_cursor() as cur:
        track = _read_track(cur, track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Faixa não encontrada")
    return track


@router.put("/tracks/{track_id}")
def update_track(track_id: int, body: TrackEditIn):
    """Grava a faixa inteira. Se o álbum veio do Discogs, cada campo que
    mudou vira correção manual — vale por cima do Discogs nas próximas
    atualizações. O histórico de audição (play_events) não é tocado."""
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="A faixa precisa de título.")
    if _clean(body.duration) and duration_to_seconds(body.duration) is None:
        raise HTTPException(status_code=422, detail="Duração inválida: use o formato m:ss (ex.: 3:45).")
    with get_cursor(commit=True) as cur:
        before = _read_track(cur, track_id)
        if not before:
            raise HTTPException(status_code=404, detail="Faixa não encontrada")
        cur.execute(
            "UPDATE tracks SET position = %s, title = %s, duration = %s, section = %s, work = %s WHERE id = %s",
            (_clean(body.position), body.title.strip(), _clean(body.duration), _clean(body.section),
             _clean(body.work), track_id),
        )
        data = body.model_dump()
        corrections.write_track_artists(cur, track_id, data["artists"], is_main=True)
        corrections.write_track_artists(cur, track_id, data["credits"], is_main=False)
        if before["release_id"] > 0:
            after = _read_track(cur, track_id)
            for field in TRACK_EDIT_FIELDS:
                if _blank_as_none(before[field]) != _blank_as_none(after[field]):
                    corrections.save(cur, "track", track_id, field, after[field])
    return {"track_id": track_id}


# --- voltar aos dados do Discogs ----------------------------------------------


def _reimport_from_discogs_json(cur, release_id: int):
    """Regrava o álbum a partir do JSON original do Discogs guardado no
    banco (releases.raw_json) — mesma rotina da atualização da coleção:
    ids de faixa e histórico de audição preservados; correções que
    sobraram são reaplicadas por cima."""
    from backend.importer.import_collection import import_release  # evita carregar o importador no startup

    cur.execute(
        """SELECT raw_json, original_year,
                  EXISTS (SELECT 1 FROM corrections WHERE entity = 'release' AND entity_id = r.id
                             AND field = 'original_year') AS year_corrected
             FROM releases r WHERE id = %s""",
        (release_id,),
    )
    row = cur.fetchone()
    if not row or not row["raw_json"]:
        raise HTTPException(status_code=409, detail="Este álbum não veio do Discogs — não há dados originais pra voltar.")
    # o importador usa cursor de tuplas; mesma conexão = mesma transação
    with cur.connection.cursor() as plain:
        import_release(plain, row["raw_json"], original_year=None if row["year_corrected"] else row["original_year"])


@router.post("/tracks/{track_id}/restore")
def restore_track(track_id: int):
    """Apaga as correções desta faixa e volta aos dados do Discogs."""
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT release_id FROM tracks WHERE id = %s", (track_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Faixa não encontrada")
        cur.execute("DELETE FROM corrections WHERE entity = 'track' AND entity_id = %s", (track_id,))
        _reimport_from_discogs_json(cur, row["release_id"])
    return {"track_id": track_id}


@router.post("/releases/{release_id}/restore")
def restore_release(release_id: int):
    """Apaga TODAS as correções do álbum (dele, das faixas e das cópias) e
    volta aos dados do Discogs. Dados das cópias (pasta, estado, notas)
    voltam ao do Discogs na próxima atualização da coleção — o valor
    original deles não fica guardado à parte."""
    with get_cursor(commit=True) as cur:
        cur.execute("SELECT 1 FROM releases WHERE id = %s", (release_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Álbum não encontrado")
        removed = len(corrections.list_for_release(cur, release_id))
        cur.execute(
            """DELETE FROM corrections
                WHERE (entity = 'release' AND entity_id = %(r)s)
                   OR (entity = 'track' AND entity_id IN (SELECT id FROM tracks WHERE release_id = %(r)s))
                   OR (entity = 'copy' AND entity_id IN (SELECT instance_id FROM collection_items WHERE release_id = %(r)s))""",
            {"r": release_id},
        )
        _reimport_from_discogs_json(cur, release_id)
    return {"release_id": release_id, "removed": removed}
