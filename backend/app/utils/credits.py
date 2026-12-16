"""Ficha técnica de cada faixa no detalhe do álbum (albums.py), com a MESMA
regra da planilha da coleção (script do usuário discogs_colecao.py):

  créditos da faixa = os da obra/medley a que ela pertence (linha "index")
                    + os da própria faixa
                    + os créditos do ÁLBUM que indicam faixas e alcançam a
                      posição dela (ex.: "Producer: Fred Maher", faixas
                      "1, 7"; "John Keane", faixas "2 to 6, 8 to 12";
                      só "A" = todas do lado A).

A interpretação do campo de faixas ("1 to 3, B2", "A") e o nome mostrado
(variação de nome do disco, sem o "(2)" de desambiguação) vêm do próprio
script — uma única regra pro app e pra planilha.
"""

from __future__ import annotations

from backend.importer.discogs_colecao import faixas_do_credito, nome_artista


def _credit(c: dict) -> dict:
    return {"name": nome_artista({"anv": c.get("anv"), "name": c.get("name") or ""}), "role": c.get("role")}


def attach_track_credits(tracks: list[dict], participants: list[dict]) -> None:
    """Completa `credits` de cada faixa (lista de {name, role}) e prepara a
    lista de participantes do álbum. `tracks` na ordem do disco, com
    `credits` = créditos próprios ({name, anv, role}) vindos do banco;
    `participants` = créditos do álbum ({name, anv, role, tracks})."""
    positions = [(t["position"] or "").strip() for t in tracks if t["type_"] != "heading"]

    album_by_position: dict[str, list[dict]] = {}
    for p in participants:
        alvo = faixas_do_credito(p.get("tracks"), positions)
        for pos in alvo or ():
            album_by_position.setdefault(pos, []).append(p)

    index_credits: list[dict] | None = None
    for t in tracks:
        own = t["credits"] or []
        inherited: list[dict] = []
        if t["type_"] == "index":
            index_credits = own
        elif t["type_"] == "track" and t.get("work") and index_credits is not None:
            inherited = index_credits  # sub-faixa: herda os créditos da obra
        else:
            index_credits = None
        targeted = album_by_position.get((t["position"] or "").strip(), []) if t["type_"] == "track" else []

        merged, seen = [], set()
        for c in [*inherited, *own, *targeted]:
            item = _credit(c)
            key = (item["name"], item["role"])
            if key not in seen:
                seen.add(key)
                merged.append(item)
        t["credits"] = merged or None

    for p in participants:
        p["name"] = _credit(p)["name"]
        p.pop("anv", None)
