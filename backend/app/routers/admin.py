"""Rotina de "baixar do Discogs e substituir a coleção" (backend/importer/
import_collection.py --refresh), disparável pelo app em vez de precisar
abrir o terminal — mas com a mesma regra de sempre: só roda a partir do
notebook, nunca em produção (ver CLAUDE.md: o token do Discogs nunca vai pro
servidor; aqui reforçamos isso no próprio código, não só por convenção).

Guarda dupla, independente uma da outra:
  1. Rodando em produção, a rotina fica bloqueada: basta PRODUCAO=1 no .env
     do servidor (RENDER, injetado pelo Render.com, também vale).
  2. DISCOGS_TOKEN/DISCOGS_USERNAME têm que estar configurados (mesma
     exigência que o script de linha de comando já tinha).
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/admin", tags=["admin"])

_lock = threading.Lock()
_state: dict = {
    "status": "idle",  # idle | running | done | error
    "progress": None,  # {"current": int, "total": int}
    "result": None,  # {"imported": int, "skipped": int, "copies": int}
    "error": None,
    "started_at": None,
    "finished_at": None,
}


def _running_in_production() -> bool:
    return bool(os.environ.get("PRODUCAO")) or bool(os.environ.get("RENDER"))


def _has_discogs_credentials() -> bool:
    return bool(os.environ.get("DISCOGS_TOKEN")) and bool(os.environ.get("DISCOGS_USERNAME"))


def _run_import_in_background():
    from backend.importer.import_collection import main as import_main

    def on_progress(current: int, total: int):
        _state["progress"] = {"current": current, "total": total}

    old_argv = sys.argv
    sys.argv = ["import_collection.py", "--refresh"]
    try:
        result = import_main(progress_callback=on_progress)
        _state["status"] = "done"
        _state["result"] = result
    except Exception as exc:  # reportado pro app via GET .../status, não derruba o processo
        _state["status"] = "error"
        _state["error"] = str(exc)
    finally:
        sys.argv = old_argv
        _state["finished_at"] = datetime.now(timezone.utc).isoformat()


@router.get("/refresh-collection/status")
def refresh_collection_status():
    return {
        **_state,
        "available": not _running_in_production() and _has_discogs_credentials(),
    }


@router.post("/refresh-collection")
def refresh_collection():
    if _running_in_production():
        raise HTTPException(status_code=403, detail="Essa rotina só roda a partir do notebook, nunca em produção.")
    if not _has_discogs_credentials():
        raise HTTPException(status_code=503, detail="DISCOGS_TOKEN/DISCOGS_USERNAME não configurados neste ambiente.")

    with _lock:
        if _state["status"] == "running":
            raise HTTPException(status_code=409, detail="Já tem uma atualização em andamento.")
        _state.update(
            status="running",
            progress=None,
            result=None,
            error=None,
            started_at=datetime.now(timezone.utc).isoformat(),
            finished_at=None,
        )

    thread = threading.Thread(target=_run_import_in_background, daemon=True)
    thread.start()
    return {"status": "started"}
