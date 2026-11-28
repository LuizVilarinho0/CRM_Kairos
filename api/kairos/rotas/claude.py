"""Tela "Conectar uma IA": aprovar/recusar o pedido do assistente (Claude, ChatGPT...) e ver/desligar as conexões (migração 035)."""
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from ..banco import ErroCRM, chamar, erro_http
from ..claude import provedor
from ..claude.montagem import endereco_base
from .sessao import usuario_logado

rotas = APIRouter(prefix="/api/claude", tags=["claude"])


@rotas.get("/info")
def info(u: dict = Depends(usuario_logado)):
    """O que a pessoa cola no assistente de IA."""
    return {"endereco": f"{endereco_base()}/mcp"}


@rotas.get("/pedido/{pid}")
def pedido(pid: str = Path(min_length=10, max_length=64), u: dict = Depends(usuario_logado)):
    p = provedor.pedido(pid)
    if not p:
        raise HTTPException(404, "Este pedido expirou. Comece a conexão de novo pelo assistente de IA.")
    destino = urlparse(str(p["params"].redirect_uri))
    return {"programa": p["programa"], "destino": destino.hostname, "usuario": u.get("nome")}


@rotas.post("/pedido/{pid}/aprovar")
def aprovar(req: Request, pid: str = Path(min_length=10, max_length=64), u: dict = Depends(usuario_logado)):
    try:
        return {"redirect": provedor.aprovar(req.state.token, pid)}
    except ErroCRM as e:
        raise erro_http(e) from None


@rotas.post("/pedido/{pid}/recusar")
def recusar(pid: str = Path(min_length=10, max_length=64), u: dict = Depends(usuario_logado)):
    destino = provedor.recusar(pid)
    if not destino:
        raise HTTPException(404, "Este pedido expirou.")
    return {"redirect": destino}


@rotas.get("/conexoes")
def conexoes(req: Request, u: dict = Depends(usuario_logado)):
    try:
        return chamar("claude_conexoes_listar", req.state.token)
    except ErroCRM:
        return []   # banco sem a migração 035


@rotas.post("/conexoes/{cid}/desligar")
def desligar(req: Request, cid: int = Path(ge=1), u: dict = Depends(usuario_logado)):
    try:
        chamar("claude_conexao_revogar", req.state.token, i=("BIGINT", cid))
    except ErroCRM as e:
        raise erro_http(e, 404) from None
    return {"ok": True}
