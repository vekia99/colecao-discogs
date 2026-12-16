"""Leva para outro banco (ex.: o banco de um servidor) os dados do Discogs já
baixados num banco (ex.: o do seu computador), sem consultar o Discogs de
novo.

Por que existe: importar direto do Discogs para produção é lento por dois
motivos que se somam. O Discogs limita a ~1 requisição por segundo (2 por
álbum: release + master), e cada gravação no banco de produção vai e volta
pela internet. O caminho rápido é:

    1. python backend/importer/import_collection.py --refresh     # no banco LOCAL (só o Discogs limita)
    2. DESTINO_DATABASE_URL=<URL de produção> python backend/importer/import_from_db.py

O passo 2 não copia tabelas: para cada álbum, chama a mesma import_release()
do importador, com o JSON original do Discogs guardado no banco de origem
(releases.raw_json). Por isso as garantias são as mesmas de uma importação
normal no destino: as faixas do destino mantêm o id (casadas por
posição/título), o histórico de audição (play_events) não é tocado, e as
correções manuais DO DESTINO são reaplicadas por cima. Correções do banco
de origem não são levadas (use importar_planilha.py ou a tela de
edição no destino).

Uso:
    DESTINO_DATABASE_URL=postgresql://... python backend/importer/import_from_db.py [--origem postgresql://...]
(--origem: padrão é o DATABASE_URL do .env, o banco local. O destino vai por
variável de ambiente, e não por argumento, pra senha não aparecer em `ps`.)

    python backend/importer/import_from_db.py --reprocessar
(regrava cada álbum do próprio banco a partir do JSON do Discogs já guardado)

Álbuns ou cópias que existem só no destino não são apagados (mesmo
comportamento do importador do Discogs).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from urllib.parse import urlparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import psycopg2
from dotenv import load_dotenv

from backend.common import db as dbmod
from backend.importer.import_collection import COPY_COLUMNS, import_release, upsert_collection_items


def _host(dsn: str) -> str:
    """host:porta/banco — pra mostrar de onde/pra onde, sem a senha."""
    u = urlparse(dsn)
    return f"{u.hostname}:{u.port or 5432}{u.path}"


def read_source(dsn: str) -> tuple[list[tuple], list[dict]]:
    """(releases, cópias) do banco de origem: o JSON original do Discogs de
    cada release com o ano do master, e as cópias físicas."""
    conn = dbmod.get_connection(dsn)
    with conn.cursor() as cur:
        cur.execute(
            """SELECT raw_json, original_year FROM releases
                WHERE id > 0 AND raw_json IS NOT NULL ORDER BY id"""
        )
        releases = cur.fetchall()
        cur.execute(
            f"""SELECT instance_id, release_id, {", ".join(COPY_COLUMNS)} FROM collection_items
                 WHERE instance_id > 0 AND release_id IN (SELECT id FROM releases WHERE id > 0 AND raw_json IS NOT NULL)
                 ORDER BY date_added"""
        )
        names = [d[0] for d in cur.description]
        copies = [dict(zip(names, row)) for row in cur.fetchall()]
        # original_year e as colunas da cópia não guardam o valor do Discogs
        # à parte: se a origem tiver correção nelas, o valor corrigido iria
        # como se fosse do Discogs. Avisa em vez de levar calado.
        cur.execute(
            """SELECT count(*) FROM corrections
                WHERE (entity = 'release' AND field = 'original_year') OR entity = 'copy'"""
        )
        leaking = cur.fetchone()[0]
    conn.close()
    if leaking:
        print(f"aviso: a origem tem {leaking} correção(ões) de ano original/cópia — esses valores corrigidos "
              f"vão para o destino como se fossem do Discogs.")
    return releases, copies


def _with_retry(conn, dsn: str, work, attempts: int = 10):
    """Roda `work(cursor)` numa transação e faz commit. Se a conexão cair
    (comum no acesso ao banco pela internet), reconecta e refaz —
    seguro porque import_release()/upsert_collection_items() são
    idempotentes. Devolve a conexão em uso (pode ser uma nova)."""
    for attempt in range(1, attempts + 1):
        try:
            if conn.closed:
                conn = dbmod.get_connection(dsn)
            with conn.cursor() as cur:
                work(cur)
            conn.commit()
            return conn
        except psycopg2.OperationalError as exc:
            if attempt == attempts:
                raise
            print(f"  conexão caiu ({str(exc).strip().splitlines()[0]}); religando, tentativa {attempt}...", flush=True)
            try:
                conn.close()
            except psycopg2.Error:
                pass
            time.sleep(min(5 * attempt, 30))
    return conn


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--destino", default=os.environ.get("DESTINO_DATABASE_URL"),
                        help="Banco que recebe os dados (ex.: produção). Prefira a variável de ambiente "
                             "DESTINO_DATABASE_URL: argumento de linha de comando aparece em `ps`, com a senha.")
    parser.add_argument("--origem", default=os.environ.get("DATABASE_URL"),
                        help="Banco com os dados do Discogs já baixados (padrão: DATABASE_URL do .env).")
    parser.add_argument("--reprocessar", action="store_true",
                        help="Regrava cada álbum no PRÓPRIO banco (origem = destino) a partir do JSON do Discogs "
                             "já guardado — pra quando o importador passa a aproveitar um campo novo do JSON.")
    parser.add_argument("--retomar-desde", metavar="DATA_HORA",
                        help="Pula os releases que o destino já regravou a partir desse momento "
                             "(releases.fetched_at), pra retomar uma rodada interrompida. Ex.: '2026-10-10 12:40'.")
    args = parser.parse_args()

    if not args.origem:
        sys.exit("Informe --origem (ou DATABASE_URL no .env).")
    if args.reprocessar:
        args.destino = args.destino or args.origem
    if not args.destino:
        sys.exit("Informe o banco de destino em DESTINO_DATABASE_URL (ou --destino).")
    if _host(args.origem) == _host(args.destino) and not args.reprocessar:
        sys.exit("Origem e destino são o mesmo banco — use --reprocessar se for essa a intenção.")

    print(f"Origem:  {_host(args.origem)}")
    print(f"Destino: {_host(args.destino)}")
    releases, copies = read_source(args.origem)
    print(f"{len(releases)} releases e {len(copies)} cópias na origem.")

    t0 = time.time()
    conn = dbmod.get_connection(args.destino)
    dbmod.apply_schema(conn)
    if args.retomar_desde:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM releases WHERE fetched_at >= %s", (args.retomar_desde,))
            done = {r[0] for r in cur.fetchall()}
        releases = [r for r in releases if r[0]["id"] not in done]
        print(f"Retomando: {len(done)} releases já regravados no destino; faltam {len(releases)}.")
    conn.commit()
    for i, (raw, original_year) in enumerate(releases, 1):
        # um álbum por transação: se a conexão cair, o que já foi fica, e o
        # álbum interrompido é refeito numa conexão nova (é idempotente)
        conn = _with_retry(conn, args.destino, lambda cur: import_release(cur, raw, original_year=original_year))
        if i % 25 == 0 or i == len(releases):
            print(f"[{i}/{len(releases)}] {time.time() - t0:.0f}s", flush=True)
    conn = _with_retry(conn, args.destino, lambda cur: upsert_collection_items(cur, copies))
    conn.close()
    print(f"Concluído em {time.time() - t0:.0f}s: {len(releases)} releases e {len(copies)} cópias gravados no destino.")


if __name__ == "__main__":
    main()
