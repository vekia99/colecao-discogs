"""Dependências compartilhadas dos routers do FastAPI."""

from __future__ import annotations

from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor

from backend.common import db as dbmod


def _is_alive(conn) -> bool:
    """Confere se a conexão do pool ainda funciona.

    Bancos gerenciados (ex.: Neon) suspendem o banco depois de alguns minutos sem uso e derruba as
    conexões abertas; o pool não percebe, e a primeira requisição depois da
    pausa receberia uma conexão morta (erro 500). Um SELECT 1 custa uma ida
    e volta curta (API e banco ficam na mesma região) e evita isso."""
    if conn.closed:
        return False
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        conn.rollback()  # encerra a transação implícita aberta pelo SELECT
        return True
    except psycopg2.Error:
        return False


@contextmanager
def get_cursor(commit: bool = False):
    """Empresta uma conexão do pool, devolve um cursor que retorna dicts
    (RealDictCursor) e devolve a conexão ao pool ao final. Conexão morta é
    fechada e trocada por uma nova antes de ser usada."""
    pool = dbmod.get_pool()
    conn = pool.getconn()
    if not _is_alive(conn):
        pool.putconn(conn, close=True)
        conn = pool.getconn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception:
        if not conn.closed:
            conn.rollback()
        raise
    finally:
        # se a conexão caiu durante a requisição, não volta pro pool
        pool.putconn(conn, close=bool(conn.closed))
