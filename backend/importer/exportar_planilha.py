"""Gera a planilha da coleção (CSV, uma linha por faixa) a partir do banco,
no mesmo formato do script discogs_colecao.py — com os dados atuais (Discogs
+ correções já feitas). É a planilha pra editar no LibreOffice e depois
importar com importar_planilha.py.

Uso:
    python backend/importer/exportar_planilha.py                    # grava discogs_colecao_<data>.csv
    python backend/importer/exportar_planilha.py --saida arq.csv
Banco: DATABASE_URL (padrão: o do .env, local). Para exportar de produção,
exporte DATABASE_URL com a URL de produção no terminal antes de rodar.

Nunca sobrescreve um arquivo existente (mesma regra do script original).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dotenv import load_dotenv

from backend.common import db as dbmod
from backend.importer import planilha as P


def write_csv(rows: list[dict], path: Path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=P.COLUNAS, delimiter=";", extrasaction="ignore",
                           quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--saida", default=f"discogs_colecao_{datetime.now():%Y%m%d_%H%M%S}.csv")
    args = parser.parse_args(argv)

    saida = Path(args.saida)
    if saida.exists():
        saida = saida.with_name(f"{saida.stem}_{datetime.now():%Y%m%d_%H%M%S}{saida.suffix}")

    conn = dbmod.get_connection()
    rows = P.render(conn)
    conn.close()
    # mesma ordem do script (coleção ordenada por artista)
    rows.sort(key=lambda r: (str(r["artista_disco"]).lower(), str(r["titulo_disco"]).lower(),
                             r["_release_id"], r["_instance_id"], int(r["faixa_n"] or 0)))
    write_csv(rows, saida)
    print(f"Pronto: {len(rows)} linhas (faixas) de {len({r['_release_id'] for r in rows})} discos gravadas em {saida}")
    return saida


if __name__ == "__main__":
    main()
