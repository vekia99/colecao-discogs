"""App FastAPI: expõe a API sob /api/* e, em produção, serve o build estático
do frontend (frontend/dist) — um único serviço (em produção).

Rodar em dev:
    uvicorn backend.app.main:app --reload --port 8000
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.app.config import settings
from backend.common import db as dbmod
from backend.app.routers import admin, albums, artists, editor, laser, needle, plays, stats, tracks

app = FastAPI(title="Minha Coleção API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    dbmod.init_pool()
    # aplica o schema (idempotente) toda vez que a API sobe — garante que um
    # deploy novo já tenha as tabelas/views em dia sem passo manual.
    conn = dbmod.get_connection()
    try:
        dbmod.apply_schema(conn)
    finally:
        conn.close()


@app.on_event("shutdown")
def shutdown():
    dbmod.close_pool()


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(stats.router)
app.include_router(artists.router)
app.include_router(albums.router)
app.include_router(tracks.router)
app.include_router(plays.router)
app.include_router(admin.router)
app.include_router(needle.router)
app.include_router(laser.router)
app.include_router(editor.router)


# --- frontend estático (build do Vite) --------------------------------
# Em dev local o diretório pode não existir ainda (frontend roda separado
# via `npm run dev`); em produção o Dockerfile builda o frontend antes de
# copiar pra cá, então isso sempre existe no container de produção.
if os.path.isdir(settings.frontend_dist):
    # /assets/* tem hash no nome do arquivo (gerado pelo build do Vite:
    # index-CBGu532c.js) — seguro cachear "pra sempre", já que qualquer
    # mudança de conteúdo gera um nome de arquivo novo.
    _ASSET_CACHE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}
    # index.html (e qualquer outro arquivo estático sem hash, tipo
    # manifest.json) precisa sempre revalidar: é ele que referencia o nome
    # com hash mais recente do JS/CSS a cada deploy. Sem isso, sem nenhum
    # Cache-Control o navegador aplica cache heurístico próprio e um app
    # instalado na tela inicial pode continuar abrindo a versão antiga por
    # um bom tempo mesmo depois de um deploy novo.
    _NO_CACHE_HEADERS = {"Cache-Control": "no-cache"}

    @app.get("/")
    @app.get("/{full_path:path}")
    def spa(full_path: str = ""):
        """Fallback de SPA: qualquer rota que não seja /api/* (incluindo a
        raiz) devolve o index.html, e o roteamento de tela fica por conta do
        React no cliente — o app não usa URLs próprias (é um app-shell com
        abas/janelas em memória), então qualquer path aqui é só esse fallback."""
        candidate = os.path.join(settings.frontend_dist, full_path)
        if full_path and os.path.isfile(candidate):
            headers = _ASSET_CACHE_HEADERS if full_path.startswith("assets/") else _NO_CACHE_HEADERS
            return FileResponse(candidate, headers=headers)
        return FileResponse(os.path.join(settings.frontend_dist, "index.html"), headers=_NO_CACHE_HEADERS)
