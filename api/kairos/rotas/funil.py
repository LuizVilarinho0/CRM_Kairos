"""Funil de vendas: negócios em kanban (migração 033).

Regras no banco: gestor vê todos, vendedor vê os dele; criar exige poder abrir o cliente/lead;
perder exige o motivo; o gestor edita as etapas. Aqui só validamos o formato e repassamos.
"""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..banco import ErroCRM, chamar, erro_http
from .sessao import exigir_tela

rotas = APIRouter(prefix="/api/funil", tags=["funil"])
_funil = exigir_tela("funil")


def _c(funcao, req: Request, status=400, **p):
    try:
        return chamar(funcao, req.state.token, **p)
    except ErroCRM as e:
        msg = str(e)
        raise erro_http(e, 404 if "não encontrado" in msg.lower() and status == 404 else status) from None


@rotas.get("/opcoes")
def opcoes(req: Request, u: dict = Depends(_funil)):
    return _c("funil_opcoes", req)


@rotas.get("/negocios")
def listar(req: Request, situacao: Literal["aberto", "ganho", "perdido", "todos"] = "aberto",
           dono_id: int | None = Query(None, ge=1), busca: str = Query("", max_length=100),
           cliente_codigo: int | None = Query(None, ge=1, le=10**12), lead_id: int | None = Query(None, ge=1),
           origem: str | None = Query(None, max_length=40), de: date | None = None, ate: date | None = None,
           u: dict = Depends(_funil)):
    import json
    f = {"situacao": situacao, "dono_id": dono_id, "busca": busca.strip() or None, "cliente_codigo": cliente_codigo,
         "lead_id": lead_id, "origem": origem, "de": de.isoformat() if de else None, "ate": ate.isoformat() if ate else None}
    return _c("negocios_listar", req, f=("JSONB", json.dumps({k: v for k, v in f.items() if v is not None})))


@rotas.get("/negocios/{nid}")
def abrir(req: Request, nid: int = Path(ge=1), u: dict = Depends(_funil)):
    return _c("negocio_abrir", req, 404, i=("BIGINT", nid))


class Negocio(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    titulo: str | None = Field(None, min_length=1, max_length=150)
    cliente_codigo: int | None = Field(None, ge=1, le=10**12)
    lead_id: int | None = Field(None, ge=1)
    etapa_id: int | None = Field(None, ge=1)
    valor: Decimal | None = Field(None, ge=0, le=Decimal("9999999999999"), decimal_places=2)
    previsao: date | None = None
    origem: str | None = Field(None, max_length=40)
    obs: str | None = Field(None, max_length=4000)
    probabilidade: int | None = Field(None, ge=0, le=100)
    dono_id: int | None = Field(None, ge=1)


class NovoNegocio(Negocio):
    titulo: str = Field(min_length=1, max_length=150)

    @model_validator(mode="after")
    def _alvo(self):
        if bool(self.cliente_codigo) == bool(self.lead_id):
            raise ValueError("escolha um cliente ou um lead")
        return self


@rotas.post("/negocios")
def criar(d: NovoNegocio, req: Request, u: dict = Depends(_funil)):
    return {"id": _c("negocio_salvar", req, i=("BIGINT", None), d=("JSONB", d.model_dump_json(exclude_unset=True)))}


@rotas.post("/negocios/{nid}")
def alterar(d: Negocio, req: Request, nid: int = Path(ge=1), u: dict = Depends(_funil)):
    campos = d.model_fields_set - {"cliente_codigo", "lead_id", "etapa_id"}
    if not campos:
        raise HTTPException(400, "Nada para alterar.")
    return {"id": _c("negocio_salvar", req, i=("BIGINT", nid), d=("JSONB", d.model_dump_json(include=campos)))}


class Mover(BaseModel):
    etapa_id: int = Field(ge=1)


@rotas.post("/negocios/{nid}/mover")
def mover(d: Mover, req: Request, nid: int = Path(ge=1), u: dict = Depends(_funil)):
    return _c("negocio_mover", req, i=("BIGINT", nid), e=("BIGINT", d.etapa_id))


class Fechar(BaseModel):
    resultado: Literal["ganho", "perdido"]
    motivo: str | None = Field(None, max_length=60)
    obs: str | None = Field(None, max_length=1000)


@rotas.post("/negocios/{nid}/fechar")
def fechar(d: Fechar, req: Request, nid: int = Path(ge=1), u: dict = Depends(_funil)):
    return _c("negocio_fechar", req, i=("BIGINT", nid), r=("TEXT", d.resultado), m=("TEXT", d.motivo), o=("TEXT", d.obs))


class Reabrir(BaseModel):
    etapa_id: int | None = Field(None, ge=1)


@rotas.post("/negocios/{nid}/reabrir")
def reabrir(d: Reabrir, req: Request, nid: int = Path(ge=1), u: dict = Depends(_funil)):
    return _c("negocio_reabrir", req, i=("BIGINT", nid), e=("BIGINT", d.etapa_id))


@rotas.post("/negocios/{nid}/excluir")
def excluir(req: Request, nid: int = Path(ge=1), u: dict = Depends(_funil)):
    _c("negocio_excluir", req, i=("BIGINT", nid))
    return {"ok": True}


class Etapa(BaseModel):
    id: int | None = Field(None, ge=1)
    nome: str = Field(min_length=1, max_length=40)
    probabilidade: int = Field(ge=0, le=100)


class Etapas(BaseModel):
    etapas: list[Etapa] = Field(min_length=1, max_length=12)


@rotas.post("/etapas")
def etapas(d: Etapas, req: Request, u: dict = Depends(_funil)):
    import json
    return _c("funil_etapas_salvar", req, d=("JSONB", json.dumps([e.model_dump() for e in d.etapas], ensure_ascii=False)))
