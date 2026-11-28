"""Home "Minhas tarefas" e busca global (migração 032).

Quem vê o quê é decidido no banco (mesmas regras da ficha do cliente e da ficha do lead).
Se o banco ainda não tem a migração 032, a Home mostra só os atalhos e a busca avisa (nada quebra).
"""
import logging

from fastapi import APIRouter, Depends, Query, Request

from ..banco import ErroCRM, SessaoExpirada, chamar
from .sessao import usuario_logado

log = logging.getLogger("kairos.hoje")
rotas = APIRouter(prefix="/api", tags=["hoje"])
SEM_MIGRACAO = "O servidor ainda não foi atualizado para esta versão. Fale com o administrador."


@rotas.get("/minhas-tarefas")
def minhas_tarefas(req: Request, dias: int = Query(7, ge=0, le=60), u: dict = Depends(usuario_logado)):
    try:
        return chamar("minhas_tarefas", req.state.token, d=("INTEGER", dias))
    except SessaoExpirada:
        raise
    except ErroCRM as e:
        log.warning("minhas_tarefas indisponível: %s", e)
        return {"disponivel": False, "tarefas": [], "retornos": [], "aviso": SEM_MIGRACAO}


@rotas.get("/busca")
def busca(req: Request, q: str = Query("", max_length=100), u: dict = Depends(usuario_logado)):
    if len(q.strip()) < 2:
        return {"clientes": [], "leads": []}
    try:
        return chamar("busca_global", req.state.token, t=("TEXT", q.strip()), l=("INTEGER", 8))
    except SessaoExpirada:
        raise
    except ErroCRM as e:
        log.warning("busca_global indisponível: %s", e)
        return {"clientes": [], "leads": [], "aviso": SEM_MIGRACAO}
