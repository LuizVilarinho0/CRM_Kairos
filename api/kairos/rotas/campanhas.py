"""Campanhas (todos veem as ativas; o gestor cria, edita e cancela) e Metas (só gestor).

O banco garante quem pode o quê: criar/editar/cancelar campanha e definir meta exigem gestor; o vendedor vê
na campanha os valores dele e, dos colegas, só a posição. Erros do banco viram resposta em principal.py.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field, field_validator

from ..banco import chamar
from .clientes import Ramo
from .sessao import exigir_tela

rotas = APIRouter(prefix="/api", tags=["campanhas"])


def _gestor_campanhas(u: dict = Depends(exigir_tela("campanhas"))) -> dict:
    if u.get("perfil") != "gestor":
        raise HTTPException(403, "Só o gestor pode fazer isso.")
    return u


# ---------------------------------------------------------------- campanhas
@rotas.get("/campanhas")
def campanhas(req: Request, u: dict = Depends(exigir_tela("campanhas"))):
    return chamar("campanhas_listar", req.state.token)


@rotas.get("/campanhas/{cid}")
def campanha(req: Request, cid: int = Path(ge=1), vendedor_id: int | None = Query(None, ge=1),
             u: dict = Depends(exigir_tela("campanhas"))):
    return chamar("campanha_abrir", req.state.token, i=("BIGINT", cid), v=("BIGINT", vendedor_id))


class Campanha(BaseModel):
    nome: str = Field(min_length=3, max_length=120)
    descricao: str | None = Field(None, max_length=1000)
    inicio: date
    fim: date
    meta_valor: float | None = Field(None, ge=0, le=999_999_999)
    produtos: list[str] = Field(default_factory=list, max_length=300)
    grupos: list[str] = Field(default_factory=list, max_length=60)
    categorias: list[Ramo] = Field(default_factory=list)
    sem_compra_dias: int | None = Field(None, ge=1, le=3650)
    incluir_oportunidades: bool = False

    @field_validator("produtos", "grupos")
    @classmethod
    def _itens_curtos(cls, v: list[str]) -> list[str]:
        if any(len(x) > 120 for x in v):
            raise ValueError("item longo demais")
        return list(dict.fromkeys(x.strip() for x in v if x.strip()))


def _salvar(req: Request, cid: int | None, dados: Campanha):
    if dados.fim < dados.inicio:
        raise HTTPException(400, "O fim da campanha deve ser depois do início.")
    if not dados.produtos and not dados.grupos:
        raise HTTPException(400, "Escolha pelo menos um produto ou linha de produto.")
    novo = chamar("campanha_salvar", req.state.token, i=("BIGINT", cid), d=("JSONB", dados.model_dump_json()))
    return {"id": novo}


@rotas.post("/campanhas")
def criar(dados: Campanha, req: Request, u: dict = Depends(_gestor_campanhas)):
    return _salvar(req, None, dados)


@rotas.post("/campanhas/{cid}")
def editar(dados: Campanha, req: Request, cid: int = Path(ge=1), u: dict = Depends(_gestor_campanhas)):
    return _salvar(req, cid, dados)


@rotas.post("/campanhas/{cid}/cancelar")
def cancelar(req: Request, cid: int = Path(ge=1), u: dict = Depends(_gestor_campanhas)):
    chamar("campanha_cancelar", req.state.token, i=("BIGINT", cid))
    return {"ok": True}


@rotas.get("/produtos")
def produtos(req: Request, busca: str = Query("", max_length=80), u: dict = Depends(exigir_tela("campanhas"))):
    return chamar("produtos_buscar", req.state.token, b=("TEXT", busca.strip() or None), l=("INTEGER", 60))


@rotas.get("/produtos/grupos")
def grupos(req: Request, u: dict = Depends(exigir_tela("campanhas"))):
    return chamar("produto_grupos", req.state.token)


# ---------------------------------------------------------------- metas
def _mes(mes: str) -> date:
    try:
        a, m = mes.split("-")
        return date(int(a), int(m), 1)
    except (ValueError, TypeError):
        raise HTTPException(400, "Mês inválido (use AAAA-MM).") from None


@rotas.get("/metas")
def metas(req: Request, mes: str = Query(..., min_length=7, max_length=7), u: dict = Depends(exigir_tela("metas"))):
    return chamar("metas_listar", req.state.token, m=("DATE", _mes(mes)))


class Meta(BaseModel):
    vendedor_id: int = Field(ge=1)
    mes: str = Field(min_length=7, max_length=7)
    valor: float | None = Field(None, ge=0, le=999_999_999)   # None = apaga a meta do mês


@rotas.post("/metas")
def definir_meta(dados: Meta, req: Request, u: dict = Depends(exigir_tela("metas"))):
    chamar("meta_definir", req.state.token, v=("BIGINT", dados.vendedor_id), m=("DATE", _mes(dados.mes)),
            x=("NUMERIC", dados.valor))
    return {"ok": True}
