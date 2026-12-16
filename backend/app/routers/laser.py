"""Controle do laser do CD player (desgastado pelas execuções de
CD). A lógica é comum com a agulha do toca-discos: ver
backend/app/utils/wear_parts.py."""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.deps import get_cursor
from backend.app.utils.wear_parts import LASER, RegisterWearPart, current_with_usage, register

router = APIRouter(prefix="/api/laser", tags=["laser"])


@router.get("")
def current_laser():
    """Laser em uso agora, com o uso calculado desde a data da troca.
    None se nenhum laser foi cadastrado ainda."""
    with get_cursor() as cur:
        return current_with_usage(cur, LASER)


@router.post("")
def register_laser(body: RegisterWearPart):
    """Registra um laser (troca nova ou primeiro cadastro)."""
    with get_cursor(commit=True) as cur:
        return register(cur, LASER, body)
