"""Controle da agulha física do toca-discos (desgastada pelas execuções de
vinil). A lógica é comum com o laser do CD player: ver
backend/app/utils/wear_parts.py."""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.deps import get_cursor
from backend.app.utils.wear_parts import NEEDLE, RegisterWearPart, current_with_usage, register

router = APIRouter(prefix="/api/needle", tags=["needle"])


@router.get("")
def current_needle():
    """Agulha em uso agora, com o uso calculado desde a data da troca.
    None se nenhuma agulha foi cadastrada ainda."""
    with get_cursor() as cur:
        return current_with_usage(cur, NEEDLE)


@router.post("")
def register_needle(body: RegisterWearPart):
    """Registra uma agulha (troca nova ou primeiro cadastro)."""
    with get_cursor(commit=True) as cur:
        return register(cur, NEEDLE, body)
