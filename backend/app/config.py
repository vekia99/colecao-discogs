"""Configuração da API lida de variáveis de ambiente (ou do .env)."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()  # se as variáveis já vierem do ambiente (systemd, Docker), aqui vira no-op.


class Settings:
    # DATABASE_URL é lido direto em backend/common/db.py, e PORT pelo uvicorn
    # (Dockerfile) — não passam por aqui.
    # diretório com o build estático do frontend (frontend/dist). Em produção
    # o Dockerfile copia o build pra cá; em dev local pode não existir —
    # nesse caso a API funciona normalmente e o frontend roda separado (vite dev).
    frontend_dist: str = os.environ.get(
        "FRONTEND_DIST", os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist")
    )


settings = Settings()
