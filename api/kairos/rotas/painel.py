"""Dashboard: meta do mês, vendido, projeção, gráficos e ranking (crm.dashboard)."""
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..banco import chamar
from .sessao import exigir_tela

rotas = APIRouter(prefix="/api", tags=["painel"])
_MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


@rotas.get("/painel")
def painel(req: Request, mes: str | None = Query(None, max_length=7), vendedor_id: int | None = Query(None, ge=1),
           u: dict = Depends(exigir_tela("dashboard"))):
    if mes and not _MES.match(mes):
        raise HTTPException(400, "Mês inválido (use AAAA-MM).")
    inicio = date.fromisoformat(f"{mes}-01") if mes else None
    # o banco decide o que a pessoa pode ver: vendedor só vê a carteira dele, mesmo pedindo outro id
    return chamar("dashboard", req.state.token, m=("DATE", inicio), v=("BIGINT", vendedor_id))


@rotas.get("/vendedores")
def vendedores(req: Request, u: dict = Depends(exigir_tela("dashboard"))):
    if u.get("perfil") != "gestor":
        return []
    return chamar("vendedores_listar", req.state.token)
