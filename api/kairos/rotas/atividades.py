"""Linha do tempo do cliente: comentários, notas e tarefas (migração 015).

Quem pode abrir o cliente (regra da ficha, no banco) pode ler e escrever. Alterar: quem escreveu, o responsável pela
tarefa ou o gestor; excluir: quem escreveu ou o gestor. Ao alterar, campo que NÃO veio = "não mexer"; vazio = "apagar".
"""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from ..banco import ErroCRM, chamar, erro_http
from .clientes import _pode_abrir_clientes

rotas = APIRouter(prefix="/api", tags=["atividades"])


def _chamar(funcao, token, status=400, **p):
    try:
        return chamar(funcao, token, **p)
    except ErroCRM as e:
        raise erro_http(e, status) from None


class Atividade(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tipo: Literal["comentario", "nota", "tarefa"] | None = None
    titulo: str | None = Field(None, max_length=200)
    texto: str | None = Field(None, max_length=8000)
    prazo: date | None = None
    prioridade: Literal["Baixa", "Média", "Alta"] | None = None
    situacao: Literal["A fazer", "Em andamento", "Concluída", "Cancelada"] | None = None
    responsavel_id: int | None = Field(None, ge=1)


@rotas.get("/atividades/opcoes")
def opcoes(req: Request, u: dict = Depends(_pode_abrir_clientes)):
    return _chamar("atividades_opcoes", req.state.token)


@rotas.get("/clientes/{codigo}/atividades")
def listar(req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_pode_abrir_clientes)):
    return _chamar("atividades_listar", req.state.token, 404, c=("BIGINT", codigo))


@rotas.post("/clientes/{codigo}/atividades")
def criar(dados: Atividade, req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_pode_abrir_clientes)):
    if not dados.tipo:
        raise HTTPException(400, "Informe o tipo do registro.")
    return {"id": _chamar("atividade_salvar", req.state.token, c=("BIGINT", codigo), i=("BIGINT", None),
                          d=("JSONB", dados.model_dump_json(exclude_unset=True)))}


@rotas.post("/clientes/{codigo}/atividades/{ident}")
def alterar(dados: Atividade, req: Request, codigo: int = Path(ge=1, le=10**12), ident: int = Path(ge=1, le=10**12),
            u: dict = Depends(_pode_abrir_clientes)):
    if "tipo" in dados.model_fields_set:
        raise HTTPException(400, "O tipo do registro não muda.")
    if not dados.model_fields_set:
        raise HTTPException(400, "Nada para alterar.")
    return {"id": _chamar("atividade_salvar", req.state.token, c=("BIGINT", codigo), i=("BIGINT", ident),
                          d=("JSONB", dados.model_dump_json(exclude_unset=True)))}


@rotas.post("/atividades/{ident}/excluir")
def excluir(req: Request, ident: int = Path(ge=1, le=10**12), u: dict = Depends(_pode_abrir_clientes)):
    _chamar("atividade_excluir", req.state.token, i=("BIGINT", ident))
    return {"ok": True}
