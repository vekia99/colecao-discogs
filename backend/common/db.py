"""Conexão com Postgres, aplicação de schema e um pool simples compartilhado
entre a API (backend/app) e os scripts de importação (backend/import)."""

from __future__ import annotations

import glob
import os

import psycopg2
from psycopg2 import pool as pg_pool

SCHEMA_DIR = os.path.join(os.path.dirname(__file__), "..", "db")

_pool: "pg_pool.SimpleConnectionPool | None" = None


def get_connection(dsn: str | None = None):
    """Conexão avulsa (usada pelos scripts de importação, que já fazem seu
    próprio controle de commit/close).

    connect_timeout e statement_timeout evitam que uma conexão fique
    pendurada indefinidamente sem erro nem timeout quando o link cai de um
    jeito "silencioso" (comum em acesso ao banco pela internet) — sem
    isso, o processo trava sem nunca lançar exceção, e um wrapper de
    auto-retry (que só reage a saída com erro) nunca percebe.

    `dsn` opcional: sem ele, usa DATABASE_URL (caso normal); com ele, conecta
    num banco específico (ex.: import_from_db.py, que lê de um e grava no outro)."""
    dsn = dsn or os.environ["DATABASE_URL"]
    return psycopg2.connect(dsn, **CONNECT_KWARGS)


# Opções de conexão usadas tanto pelos scripts quanto pelo pool da API.
CONNECT_KWARGS = dict(
    # um banco gerenciado suspenso pode levar alguns segundos pra "acordar" o banco suspenso
    connect_timeout=15,
    options="-c statement_timeout=30000",
    # detecta em ~20 s uma conexão que caiu sem avisar (comum em acesso pela
    # internet), em vez de esperar minutos pelo TCP do sistema
    keepalives=1,
    keepalives_idle=10,
    keepalives_interval=5,
    keepalives_count=2,
    tcp_user_timeout=20000,
)


def init_pool(minconn: int = 1, maxconn: int = 5):
    """Cria o pool de conexões da API. Chamado uma vez no startup do FastAPI."""
    global _pool
    if _pool is None:
        _pool = pg_pool.SimpleConnectionPool(minconn, maxconn, dsn=os.environ["DATABASE_URL"], **CONNECT_KWARGS)
    return _pool


def get_pool() -> pg_pool.SimpleConnectionPool:
    if _pool is None:
        raise RuntimeError("Pool não inicializado — chame init_pool() no startup.")
    return _pool


def close_pool():
    global _pool
    if _pool is not None:
        _pool.closeall()
        _pool = None


def apply_schema(conn):
    """Aplica, em ordem, todos os arquivos .sql de backend/db/ (nome com
    prefixo numérico define a ordem). Cada arquivo é idempotente
    (CREATE TABLE/INDEX/VIEW IF NOT EXISTS ou CREATE OR REPLACE VIEW), então
    rodar de novo é sempre seguro e nunca apaga dado existente."""
    paths = sorted(glob.glob(os.path.join(SCHEMA_DIR, "*.sql")))
    with conn.cursor() as cur:
        for path in paths:
            with open(path, encoding="utf-8") as f:
                cur.execute(f.read())
    conn.commit()
