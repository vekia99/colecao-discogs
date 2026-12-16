"""Importa a planilha da coleção editada pelo usuário (CSV no formato do
script discogs_colecao.py — ver planilha.py) como correções manuais.

Como funciona:
  1. Remonta, a partir do banco, a mesma planilha (planilha.render).
  2. Compara célula a célula com a planilha do usuário. Linhas são casadas
     por (release_id, instance_id, faixa_n).
  3. Cada diferença numa coluna editável vira uma correção (tabela
     `corrections`, source 'csv'), que vale por cima do Discogs e sobrevive
     a toda atualização da coleção. Histórico de audição nunca é tocado.

Sem --aplicar, só lista as diferenças (sempre a lista completa, sem filtro).

Uso:
    python backend/importer/importar_planilha.py planilha.csv              # mostra o que mudou
    python backend/importer/importar_planilha.py planilha.csv --aplicar    # grava
Banco: DATABASE_URL (padrão: o do .env, local). Para produção, exporte
DATABASE_URL com a URL de produção no terminal antes de rodar.

O que NÃO vira correção (só aviso): colunas só de leitura (master_id,
qualidade_dados, comunidade_*, url_discogs), colunas que o script calcula
de outras (duracao_seg <- duracao, compositores <- créditos: edite a
coluna de origem), números que o LibreOffice alterou (ex.: catálogo
"423.023" virando "423023"), data encurtada ("1971-11-00" -> "1971") e
mudança em crédito que vale para várias faixas feita em uma faixa só.

Planilha baixada direto do Discogs (discogs_colecao.py) não tem as suas
correções: onde ela traz o valor ORIGINAL do Discogs num campo que você
corrigiu, a correção é mantida (aviso). --voltar-ao-discogs desliga isso.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor

from backend.common import corrections
from backend.common import db as dbmod
from backend.importer import planilha as P

# gêneros do Discogs com vírgula no nome — não podem ser quebrados na lista
GENRES_WITH_COMMA = ("Folk, World, & Country",)

COLUNAS_SO_LEITURA = ("master_id", "qualidade_dados", "comunidade_tem", "comunidade_quer",
                      "comunidade_nota", "url_discogs")


# --- leitura de valores da planilha -------------------------------------------


def _txt(value) -> str:
    return "" if value is None else str(value).strip()


def split_list(text: str) -> list[str]:
    """'Rock, Folk, World, & Country' -> ['Folk, World, & Country', 'Rock']"""
    for i, name in enumerate(GENRES_WITH_COMMA):
        text = text.replace(name, f"\x00{i}\x00")
    items = []
    for item in text.split(","):
        item = item.strip()
        for i, name in enumerate(GENRES_WITH_COMMA):
            item = item.replace(f"\x00{i}\x00", name)
        if item and item not in items:
            items.append(item)
    return items


def _year(text: str):
    text = _txt(text)
    return int(text) if text.isdigit() and int(text) > 0 else None


def _same(col: str, csv_value: str, db_value) -> bool:
    a, b = _txt(csv_value), _txt(db_value)
    if col in ("generos", "estilos"):
        return sorted(split_list(a)) == sorted(split_list(b))
    if col in ("ano", "ano_original", "minha_avaliacao"):
        return (a or "0") == (b or "0")  # o script escreve "0" ou "" pro mesmo vazio
    return a == b


def libreoffice_mangled(csv_value: str, db_value: str) -> bool:
    """O LibreOffice converte texto que parece número: "423.023" vira
    "423023", "0602498643549" perde o zero. Não é edição do usuário."""
    a, b = _txt(csv_value), _txt(db_value)
    return bool(a) and a != b and re.fullmatch(r"\d+", a) and re.sub(r"\D", "", b).lstrip("0") == a.lstrip("0")


def _split_names(text: str, known: set[str]) -> list[str]:
    """'A, B, Earth, Wind & Fire' -> nomes, juntando de volta pedaços que
    formam um nome conhecido com vírgula (ex.: 'Earth, Wind & Fire')."""
    tokens = [t.strip() for t in text.split(", ")]
    names, i = [], 0
    while i < len(tokens):
        for j in range(len(tokens), i, -1):
            candidate = ", ".join(tokens[i:j])
            if j == i + 1 or candidate in known:
                names.append(candidate)
                i = j
                break
    return [n for n in names if n]


def parse_credits(text: str, known: set[str]) -> list[tuple[str, str]]:
    """'Bass: Fulano | Written-By: A, B' -> [('Bass','Fulano'), ('Written-By','A'), ...]"""
    out = []
    for part in _txt(text).split(" | "):
        if not part.strip():
            continue
        role, sep, names = part.rpartition(": ")
        if not sep:
            role, names = "", part
        for name in _split_names(names, known):
            out.append((role.strip(), name))
    return out


def _rebuild_credits(text: str, available: list[dict]) -> list[dict]:
    """Créditos digitados na planilha -> lista de créditos, reaproveitando
    (com id, nome real e variação) os já existentes de mesmo papel e nome."""
    pool = list(available)
    known = {P.nome_artista(c) for c in pool}
    result = []
    for role, name in parse_credits(text, known):
        tracks = None
        m = re.fullmatch(r"(.*) \(faixas (.+)\)", role)  # crédito de faixas que o script não casou
        if m:
            role, tracks = m.group(1), m.group(2)
        match = next((c for c in pool if (c.get("role") or "").strip() == role and P.nome_artista(c) == name), None)
        if match:
            pool.remove(match)
            result.append(match)
        else:
            result.append({"id": None, "name": name, "anv": "", "role": role, "tracks": tracks or ""})
    return result


def _credit_out(c: dict) -> dict:
    return {"artist_id": c.get("id"), "name": c.get("name"), "anv": c.get("anv") or None,
            "role": c.get("role") or None, "tracks": c.get("tracks") or None}


def parse_artists(text: str, current: list[dict]) -> tuple[list[dict], str | None]:
    """'A & B' -> artistas, mantendo id/variação dos que não mudaram.
    Tenta separar pelos mesmos conectores ('&', 'feat.', ',') que os atuais
    têm; se a estrutura mudou (outro número de artistas), grava o texto como
    um artista só e devolve um aviso."""
    text = _txt(text)
    if current:
        names, rest, ok = [], text, True
        for a in current[:-1]:
            j = (a.get("join") or "").strip()
            sep = ", " if not j or j == "," else f" {j} "
            head, found, rest = rest.partition(sep)
            if not found:
                ok = False
                break
            names.append(head)
        if ok:
            names.append(rest)
            out = []
            for a, name in zip(current, names):
                if name == P.nome_artista(a):
                    out.append({"artist_id": a.get("id"), "name": a.get("name"), "anv": a.get("anv") or None,
                                "join_relation": a.get("join") or None})
                else:
                    out.append({"artist_id": None, "name": name, "anv": None, "join_relation": a.get("join") or None})
            return out, None
    warning = None
    if current:
        warning = f"artistas '{text}': não deu pra separar como antes; gravado como um artista só"
    return ([{"artist_id": None, "name": text, "anv": None, "join_relation": None}] if text else []), warning


def parse_formats(text: str, current: list[dict]) -> list[dict]:
    """'1x Vinyl, LP, Album + 1x CD' -> formatos (um por ' + ')."""
    out = []
    for i, part in enumerate(p for p in _txt(text).split(" + ") if p.strip()):
        cur = current[i] if i < len(current) else None
        items = [x.strip() for x in part.split(", ")]
        m = re.fullmatch(r"(\S+)x\s+(.*)", items[0])
        qty, name = (m.group(1), m.group(2)) if m else ("1", items[0])
        rest = items[1:]
        text_ = None
        if cur and cur.get("text") and rest and rest[-1] == cur["text"]:
            text_, rest = rest[-1], rest[:-1]
        out.append({"name": name, "qty": qty, "text": text_, "descriptions": rest})
    return out


def parse_labels(names_text: str, catnos_text: str) -> list[dict]:
    names = [n.strip() for n in _txt(names_text).split("; ")]
    catnos = [c.strip() for c in _txt(catnos_text).split("; ")]
    n = max(len(names), len(catnos))
    names += [""] * (n - len(names))
    catnos += [""] * (n - len(catnos))
    return [{"name": a, "catno": b or None} for a, b in zip(names, catnos) if a or b]


def parse_companies(text: str) -> list[dict]:
    out = []
    for part in _txt(text).split(" | "):
        if part.strip():
            kind, _, name = part.partition(": ")
            out.append({"entity_type_name": kind.strip() or None, "name": name.strip()})
    return out


def parse_identifiers(text: str) -> list[dict]:
    out = []
    for part in _txt(text).split(" | "):
        if not part.strip():
            continue
        left, _, value = part.partition(": ")
        m = re.fullmatch(r"(.*?) \((.*)\)", left.strip())
        kind, desc = (m.group(1), m.group(2)) if m else (left.strip(), None)
        out.append({"type": kind or None, "description": desc, "value": value.strip()})
    return out


# --- comparação ---------------------------------------------------------------


class Plan:
    """O que mudou: correções a gravar, faixas novas e avisos."""

    def __init__(self):
        self.changes: list[dict] = []    # {entity, entity_id, field, value, label, before, after, col}
        self.new_tracks: list[dict] = []  # {release_id, position, title, duration, label}
        self.warnings: list[str] = []

    def change(self, entity, entity_id, field, value, label, before, after, col):
        self.changes.append(dict(entity=entity, entity_id=entity_id, field=field, value=value,
                                 label=label, before=_txt(before), after=_txt(after), col=col))

    def keep_corrections(self, start: int, existing: set, rows: list[dict], original: dict, keep_discogs: bool):
        """Proteção das correções do usuário contra planilha baixada direto
        do Discogs (pelo discogs_colecao.py), que não as tem: se o campo tem
        correção e a planilha traz exatamente o valor ORIGINAL do Discogs,
        a correção é mantida (aviso), em vez de "voltar ao Discogs"."""
        if keep_discogs or not original:
            return
        kept = []
        for ch in self.changes[start:]:
            if (ch["entity"], ch["entity_id"], ch["field"]) in existing and ch["entity"] != "copy":
                ref = next((r for r in rows if _txt(r.get(ch["col"])) == ch["after"]), None)
                orig = original.get((int(ref["instance_id"]), _txt(ref.get("faixa_n")))) if ref else None
                if orig is not None and _same(ch["col"], ch["after"], orig.get(ch["col"])):
                    self.warnings.append(f"{ch['label']}: '{ch['col']}' na planilha é o valor original do Discogs "
                                         f"({ch['after']!r}) — sua correção ({ch['before']!r}) foi mantida.")
                    continue
            kept.append(ch)
        self.changes[start:] = kept

    def only_columns(self, columns: set[str]):
        """Mantém só as alterações das colunas indicadas (--colunas)."""
        self.changes = [ch for ch in self.changes if ch["col"] in columns]
        if "titulo_faixa" not in columns:
            self.new_tracks = []


def _one_value(rows: list[dict], col: str, baseline: str, label: str, plan: Plan):
    """O valor novo de uma coluna que se repete em várias linhas (dado do
    álbum ou da cópia): só aceita se as linhas que mudaram concordam."""
    changed = {_txt(r.get(col)) for r in rows if col in r and not _same(col, r.get(col), baseline)}
    if not changed:
        return None
    if len(changed) > 1:
        plan.warnings.append(f"{label}: coluna '{col}' com valores diferentes em linhas do mesmo disco "
                             f"({sorted(changed)}) — não alterado.")
        return None
    return changed.pop()


def plan_changes(conn, csv_rows: list[dict], keep_discogs: bool = False) -> Plan:
    """keep_discogs=True desliga a proteção das correções (ver
    Plan.keep_corrections): valor original do Discogs na planilha substitui
    a correção."""
    plan = Plan()
    by_release: dict = defaultdict(list)
    for r in csv_rows:
        if _txt(r.get("release_id")).lstrip("-").isdigit():
            by_release[int(r["release_id"])].append(r)

    with conn.cursor(cursor_factory=RealDictCursor) as c:
        c.execute("SELECT id FROM releases")
        known_ids = {r["id"] for r in c.fetchall()}
    for release_id, rows in by_release.items():
        if release_id not in known_ids:
            plan.warnings.append(f"álbum {release_id} ({_txt(rows[0].get('titulo_disco'))!r}) não está no banco — "
                                 f"rode a atualização do Discogs se ele entrou na coleção agora.")
            continue
        start = len(plan.changes)
        _plan_release(conn, release_id, rows, plan)
        if len(plan.changes) > start and not keep_discogs:
            plan.keep_corrections(start, _existing_corrections(conn, release_id), rows,
                                  P.render_discogs_original(conn, release_id), keep_discogs)
    return plan


def _existing_corrections(conn, release_id: int) -> set:
    with conn.cursor() as c:
        return {(r["entity"], r["entity_id"], r["field"]) for r in corrections.list_for_release(c, release_id)}


def _plan_release(conn, release_id: int, rows: list[dict], plan: Plan):
    base_rows = P.render(conn, [release_id])
    if not base_rows:
        return
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        rel = P.release_from_db(c, release_id)
    base = base_rows[0]
    label = f"{base['titulo_disco']} ({release_id})"
    ro = {col for col in COLUNAS_SO_LEITURA for r in rows if col in r and _txt(r[col]) != _txt(base.get(col))}
    if ro - {"comunidade_tem", "comunidade_quer", "comunidade_nota"}:
        plan.warnings.append(f"{label}: colunas só de leitura alteradas e ignoradas: {sorted(ro)}")

    # --- dados do álbum ---
    def album(col):
        return _one_value(rows, col, base.get(col), label, plan)

    simple = {"titulo_disco": ("title", _txt), "data_lancamento": ("released", lambda v: _txt(v) or None),
              "pais": ("country", lambda v: _txt(v) or None), "ano": ("year", _year),
              "ano_original": ("original_year", _year), "notas_disco": ("notes", lambda v: _txt(v) or None),
              "generos": ("genres", split_list), "estilos": ("styles", split_list)}
    for col, (field, parse) in simple.items():
        new = album(col)
        if new is None:
            continue
        if col == "data_lancamento" and new and _txt(base.get(col)).startswith(new):
            plan.warnings.append(f"{label}: data '{new}' é só o começo da que está no banco "
                                 f"('{base.get(col)}') — não encurtada.")
            continue
        plan.change("release", release_id, field, parse(new), label, base.get(col), new, col)

    new = album("artista_disco")
    if new is not None:
        artists, warning = parse_artists(new, rel["artists"])
        if warning:
            plan.warnings.append(f"{label}: {warning}")
        plan.change("release", release_id, "artists", artists, label, base["artista_disco"], new, "artista_disco")

    new_names, new_catnos = album("gravadoras"), album("catalogo")
    if new_catnos is not None and libreoffice_mangled(new_catnos, base["catalogo"]):
        plan.warnings.append(f"{label}: catálogo '{new_catnos}' parece alterado pelo LibreOffice "
                             f"(era '{base['catalogo']}') — ignorado.")
        new_catnos = None
    if new_names is not None or new_catnos is not None:
        labels = parse_labels(new_names if new_names is not None else base["gravadoras"],
                              new_catnos if new_catnos is not None else base["catalogo"])
        plan.change("release", release_id, "labels", labels, label,
                    f"{base['gravadoras']} / {base['catalogo']}",
                    f"{new_names if new_names is not None else base['gravadoras']} / "
                    f"{new_catnos if new_catnos is not None else base['catalogo']}",
                    "gravadoras" if new_names is not None else "catalogo")

    new = album("formato")
    if new is not None:
        plan.change("release", release_id, "formats", parse_formats(new, rel["formats"]), label, base["formato"], new,
                    "formato")
    new = album("empresas")
    if new is not None:
        plan.change("release", release_id, "companies", parse_companies(new), label, base["empresas"], new, "empresas")
    new = album("identificadores")
    if new is not None:
        plan.change("release", release_id, "identifiers", parse_identifiers(new), label, base["identificadores"], new,
                    "identificadores")

    new = album("creditos_disco")
    if new is not None:
        # créditos que valem para faixas específicas aparecem nas faixas, não
        # aqui — ficam como estão; só os gerais são substituídos
        positions = [_txt(r.get("posicao")) for r in base_rows if r["_instance_id"] == base["_instance_id"]]
        general = [c for c in rel["extraartists"]
                   if P.faixas_do_credito(c.get("tracks"), positions) is None
                   or not (P.faixas_do_credito(c.get("tracks"), positions) & set(positions))]
        specific = [c for c in rel["extraartists"] if c not in general]
        rebuilt = _rebuild_credits(new, general) + specific
        plan.change("release", release_id, "extraartists", [_credit_out(c) for c in rebuilt],
                    label, base["creditos_disco"], new, "creditos_disco")

    # --- dados de cada cópia ---
    base_by_copy = defaultdict(list)
    for b in base_rows:
        base_by_copy[b["_instance_id"]].append(b)
    rows_by_copy = defaultdict(list)
    for r in rows:
        if _txt(r.get("instance_id")).lstrip("-").isdigit():
            rows_by_copy[int(r["instance_id"])].append(r)
    copy_fields = {"pasta": "folder_name", "data_adicao": "date_added", "minha_avaliacao": "user_rating",
                   **{nome: col for nome, col in P.CAMPOS_USUARIO.values()}}
    for instance_id, crows in rows_by_copy.items():
        if instance_id not in base_by_copy:
            plan.warnings.append(f"{label}: cópia {instance_id} não está no banco — ignorada.")
            continue
        b = base_by_copy[instance_id][0]
        clabel = f"{label} cópia {instance_id}"
        for col, field in copy_fields.items():
            new = _one_value(crows, col, b.get(col, ""), clabel, plan)
            if new is None:
                continue
            if field == "date_added":
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", new):
                    plan.warnings.append(f"{clabel}: data_adicao '{new}' não é AAAA-MM-DD — ignorada.")
                    continue
                value = f"{new}T12:00:00-08:00"  # meio-dia no fuso do Discogs: o dia não muda
            elif field == "user_rating":
                value = int(new) if new.isdigit() else None
            else:
                value = new or None
            plan.change("copy", instance_id, field, value, clabel, b.get(col, ""), new, col)

    # --- faixas (a planilha repete as faixas pra cada cópia; agrupa por faixa_n) ---
    first_copy = base["_instance_id"]
    base_tracks = {int(b["faixa_n"]): b for b in base_rows if b["_instance_id"] == first_copy and b.get("faixa_n")}
    rows_by_n = defaultdict(list)
    for r in rows:
        if _txt(r.get("faixa_n")).isdigit():
            rows_by_n[int(r["faixa_n"])].append(r)
    nodes = _track_nodes(rel)
    for n, trows in sorted(rows_by_n.items()):
        b = base_tracks.get(n)
        if b is None:
            t = trows[0]
            plan.new_tracks.append(dict(release_id=release_id, position=_txt(t.get("posicao")) or None,
                                        title=_txt(t.get("titulo_faixa")), duration=_txt(t.get("duracao")) or None,
                                        label=f"{label} faixa nova {n}"))
            continue
        _plan_track(b, trows, nodes.get(b["_track_id"]), rel, base_rows, label, plan)
    missing = set(base_tracks) - set(rows_by_n)
    if missing and rows_by_n:
        plan.warnings.append(f"{label}: faixa(s) {sorted(missing)} não estão na planilha — nada é apagado.")


def _track_nodes(rel: dict) -> dict:
    """track_id -> (nó da faixa no tracklist, nó do index pai ou None)."""
    out = {}
    for t in rel["tracklist"]:
        out[t["_track_id"]] = (t, None)
        for s in t.get("sub_tracks") or []:
            out[s["_track_id"]] = (s, t)
    return out


def _derived_edited(trows: list[dict], col: str, db_value) -> bool:
    """'duracao_seg' e 'compositores' o script CALCULA de 'duracao' e dos
    créditos. Por isso não são editáveis (senão importar a mesma planilha
    duas vezes poderia desfazer uma edição: depois da primeira, a coluna
    calculada fica desatualizada e "contradiz" o que foi gravado). Aqui só
    se detecta se o usuário mexeu nela — valor diferente do que a própria
    linha dá — pra avisar onde editar."""
    for r in trows:
        if col not in r:
            continue
        if col == "duracao_seg":
            expected = P.segundos(_txt(r.get("duracao")))
        else:
            expected = P.compositores([{"role": role, "name": name}
                                       for c in ("creditos_faixa", "creditos_disco")
                                       for role, name in parse_credits(r.get(c), set())])
        # diferente do banco E do que a própria linha calcula = mexeram nela
        # (só desatualizada pela edição da coluna de origem = igual ao banco)
        if _txt(r.get(col)) not in (_txt(expected), _txt(db_value)):
            return True
    return False


def _plan_track(b: dict, trows: list[dict], node_parent, rel: dict, base_rows, label: str, plan: Plan):
    track_id = b["_track_id"]
    tlabel = f"{label} faixa {b['posicao'] or b['faixa_n']}"

    def track(col):
        return _one_value(trows, col, b.get(col), tlabel, plan)

    for col, field in {"posicao": "position", "titulo_faixa": "title", "secao": "section", "obra": "work"}.items():
        new = track(col)
        if new is not None:
            plan.change("track", track_id, field, new or None, tlabel, b.get(col), new, col)

    new_dur = track("duracao")
    if new_dur is not None:
        plan.change("track", track_id, "duration", new_dur or None, tlabel, b.get("duracao"), new_dur, "duracao")

    # colunas calculadas pelo script: só leitura (ver _derived_edited)
    for col, source, hint in (("duracao_seg", "duracao", "edite a coluna duracao (m:ss)"),
                              ("compositores", "creditos_faixa", "edite creditos_faixa (ex.: 'Written-By: Nome')")):
        if _derived_edited(trows, col, b.get(col)):
            plan.warnings.append(f"{tlabel}: '{col}' é calculada a partir de '{source}' e foi ignorada — {hint}.")

    if node_parent is None:
        return
    node, parent = node_parent

    new = track("artista_faixa")
    if new is not None:
        current = node.get("artists") or []
        if not current and new in {_txt(r.get("artista_disco")) for r in trows}:
            pass  # continua sem artista próprio (a planilha repete o do álbum)
        else:
            artists, warning = parse_artists(new, current)
            if warning:
                plan.warnings.append(f"{tlabel}: {warning}")
            plan.change("track", track_id, "artists", artists, tlabel, b["artista_faixa"], new, "artista_faixa")

    # créditos da faixa = do index pai + próprios + do álbum que apontam pra ela;
    # só os próprios mudam aqui
    positions = [_txt(r.get("posicao")) for r in base_rows if r["_instance_id"] == b["_instance_id"]]
    pos = _txt(b["posicao"])
    inherited = list((parent or {}).get("extraartists") or []) + [
        c for c in rel["extraartists"] if pos in (P.faixas_do_credito(c.get("tracks"), positions) or set())]
    own = list(node.get("extraartists") or [])
    new_credits = track("creditos_faixa")
    if new_credits is not None:
        rebuilt = _rebuild_credits(new_credits, inherited + own)
        kept_inherited = [c for c in rebuilt if any(c is i for i in inherited)]
        if len(kept_inherited) != len(inherited):
            plan.warnings.append(f"{tlabel}: crédito que vale pra várias faixas (do álbum ou da obra) foi "
                                 f"removido só nesta faixa — edite em creditos_disco; o resto foi aplicado.")
        own_new = [c for c in rebuilt if not any(c is i for i in inherited)]
        plan.change("track", track_id, "credits", [_credit_out(c) for c in own_new], tlabel,
                    b["creditos_faixa"], new_credits, "creditos_faixa")


# --- aplicação -----------------------------------------------------------------


def apply_plan(conn, plan: Plan):
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        releases, copies = set(), set()
        for ch in plan.changes:
            corrections.save(c, ch["entity"], ch["entity_id"], ch["field"], ch["value"], source="csv")
            if ch["entity"] == "copy":
                copies.add(ch["entity_id"])
            elif ch["entity"] == "release":
                releases.add(ch["entity_id"])
            else:
                c.execute("SELECT release_id FROM tracks WHERE id = %s", (ch["entity_id"],))
                releases.add(c.fetchone()["release_id"])
        for t in plan.new_tracks:
            # faixa nova vai pro fim; as correções dela a protegem de ser
            # apagada numa atualização do Discogs (que não a conhece)
            c.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 AS n FROM tracks WHERE release_id = %s",
                      (t["release_id"],))
            c.execute(
                """INSERT INTO tracks (release_id, position, type_, title, duration, sort_order)
                   VALUES (%s, %s, 'track', %s, %s, %s) RETURNING id""",
                (t["release_id"], t["position"], t["title"], t["duration"], c.fetchone()["n"]),
            )
            track_id = c.fetchone()["id"]
            for field in ("position", "title", "duration"):
                corrections.save(c, "track", track_id, field, t[field], source="csv")
            releases.add(t["release_id"])
        for release_id in releases:
            corrections.apply_release(c, release_id)
        for instance_id in copies:
            corrections.apply_copy(c, instance_id)
    conn.commit()


def read_csv(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def print_plan(plan: Plan):
    for w in plan.warnings:
        print(f"aviso: {w}")
    for ch in plan.changes:
        print(f"[{ch['entity']} {ch['field']}] {ch['label']}: {ch['before']!r} -> {ch['after']!r}")
    for t in plan.new_tracks:
        print(f"[faixa nova] {t['label']}: {t['position']!r} {t['title']!r} {t['duration']!r}")
    print(f"\n{len(plan.changes)} alteração(ões), {len(plan.new_tracks)} faixa(s) nova(s), {len(plan.warnings)} aviso(s).")


def main(argv=None):
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv_path")
    parser.add_argument("--aplicar", action="store_true", help="Grava as alterações (sem isso, só mostra).")
    parser.add_argument("--colunas", help="Só estas colunas da planilha, separadas por vírgula "
                                          "(ex.: ano_original,data_lancamento). Padrão: todas.")
    parser.add_argument("--voltar-ao-discogs", action="store_true",
                        help="Valor original do Discogs na planilha SUBSTITUI a sua correção (por padrão, a "
                             "correção é mantida, pra uma planilha baixada direto do Discogs não desfazê-las).")
    args = parser.parse_args(argv)

    conn = dbmod.get_connection()
    dbmod.apply_schema(conn)
    plan = plan_changes(conn, read_csv(args.csv_path), keep_discogs=args.voltar_ao_discogs)
    if args.colunas:
        plan.only_columns({c.strip() for c in args.colunas.split(",") if c.strip()})
    print_plan(plan)
    if args.aplicar and (plan.changes or plan.new_tracks):
        apply_plan(conn, plan)
        print("Gravado.")
    elif not args.aplicar:
        print("Nada foi gravado. Rode de novo com --aplicar para gravar.")
    conn.close()
    return plan


if __name__ == "__main__":
    main()
