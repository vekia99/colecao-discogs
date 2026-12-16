"""Fixtures do ambiente de teste da rotina de importação/reimportação da
coleção (backend/importer/import_collection.py).

Roda inteiramente contra o banco `db-test` do docker-compose.yml — um
Postgres separado do banco de desenvolvimento e, mais importante, separado
de qualquer banco de produção. Nunca aponta pra dado real.

Como rodar (ver README, "Testando a rotina de atualização"):
    TEST_DATABASE_URL=postgresql://...:5432/discogs_test .venv/bin/pytest backend/tests
ou, com Docker, `docker compose up -d db-test` e só `.venv/bin/pytest backend/tests`
(o padrão abaixo já aponta pro db-test da porta 5433).
"""

from __future__ import annotations

import os

import pytest

# mesmo valor default do serviço `db-test` em docker-compose.yml — só
# precisa sobrescrever via env var se o banco de teste estiver em outro
# host/porta (ex.: rodando os testes dentro de um container).
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://discogs:discogs@localhost:5433/discogs_test")


@pytest.fixture(autouse=True, scope="session")
def _force_test_database_url():
    """Trava DATABASE_URL pro banco de teste durante toda a sessão —
    proteção contra qualquer código do importador (que lê
    `os.environ["DATABASE_URL"]` diretamente, ver backend/common/db.py)
    acabar conectando no banco de desenvolvimento ou produção por engano."""
    original = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    yield
    if original is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = original


@pytest.fixture()
def db_conn():
    """Conexão com o banco de teste, schema aplicado e completamente limpo
    antes de cada teste (TRUNCATE ... CASCADE a partir das tabelas "raiz" —
    pega qualquer tabela nova que passe a referenciar releases/artists/labels
    sem precisar manter uma lista manual)."""
    from backend.common import db as dbmod

    conn = dbmod.get_connection()
    dbmod.apply_schema(conn)
    with conn.cursor() as cur:
        cur.execute("TRUNCATE releases, artists, labels RESTART IDENTITY CASCADE")
        # corrections não tem FK (de propósito, ver 003_correcoes.sql),
        # então o CASCADE acima não chega nela
        cur.execute("TRUNCATE corrections")
        # agulha e laser também não têm FK (ver 002_audicao.sql)
        cur.execute("TRUNCATE needles, lasers RESTART IDENTITY")
    conn.commit()
    yield conn
    conn.close()
