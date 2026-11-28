"""Consulta SPC na ficha do cliente e na ficha do lead (só consulta). A conversa com o SPC fica em kairos/spc.py.

Quem pode consultar, o limite do mês, o reaproveitamento (30 dias) e o histórico são regras do banco
(migrações 002, 028 e 029). O documento consultado vem do cadastro (cliente ou lead): a tela só manda o(s) motivo(s).
"""
import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field

from .. import spc
from ..banco import SessaoExpirada, chamar
from .clientes import _pode_abrir_clientes
from .sessao import exigir_tela

log = logging.getLogger("kairos.spc")
rotas = APIRouter(prefix="/api", tags=["spc"])

Motivo = Literal[spc.MOTIVOS]


class Pedido(BaseModel):
    motivos: list[Motivo] = Field(min_length=1, max_length=len(spc.MOTIVOS))   # um ou mais
    senha: str = Field(min_length=1, max_length=200)   # a pessoa confirma a própria senha


def _situacao(req: Request, funcao_ultima: str, id_: int) -> dict:
    """Pode consultar? Está ligado? Uso do mês e a última consulta (se ainda vale)."""
    uso = chamar("spc_uso_mes", req.state.token) or {}
    base = spc.situacao() | {"motivos": list(spc.MOTIVOS)}
    if not uso.get("pode"):
        return base | {"pode": False}
    ultima = chamar(funcao_ultima, req.state.token, c=("BIGINT", id_))
    return base | {"pode": True, "usadas": uso.get("usadas"), "limite": uso.get("limite"),
                   "cache_dias": uso.get("cache_dias"), "custo": spc.custo(), "ultima": ultima}


def _consultar(req: Request, funcao_abrir: str, id_: int, d: Pedido) -> dict:
    s = spc.situacao()
    if not s["ligado"]:
        raise HTTPException(400, s["aviso"])
    # senha de novo antes de consultar (migração 030): errada conta nas tentativas; na 5ª bloqueia e encerra a sessão
    conf = chamar("senha_conferir", req.state.token, s=("TEXT", d.senha), m=("TEXT", "consulta_spc")) or {}
    if not conf.get("ok"):
        if conf.get("saiu"):
            raise SessaoExpirada(conf.get("mensagem") or "Acesso bloqueado. Entre novamente.")
        raise HTTPException(400, conf.get("mensagem") or "Senha incorreta.")
    motivo = "; ".join(dict.fromkeys(d.motivos))   # sem repetir, na ordem escolhida
    ini = chamar(funcao_abrir, req.state.token, c=("BIGINT", id_), m=("TEXT", motivo), o=("TEXT", spc.origem()))
    if ini.get("pronto"):   # mesmo documento consultado há pouco: reaproveitada, sem custo
        return ini["resultado"]
    try:
        res = spc.consultar(ini["tipo"], ini["documento"])
    except spc.ErroSPC as e:
        res = {"erro": str(e)}
    except Exception:  # noqa: BLE001 — nunca deixar a consulta pendurada
        log.exception("consulta SPC %s: falha inesperada", ini["consulta_id"])
        res = {"erro": spc.INDISPONIVEL}
    return chamar("spc_concluir", req.state.token, i=("BIGINT", ini["consulta_id"]),
                  r=("JSONB", json.dumps(res, ensure_ascii=False, default=str)), s=("BOOLEAN", False),
                  v=("NUMERIC", 0 if "erro" in res else spc.custo()))


# ---------------------------------------------------------------- cliente (ERP)
@rotas.get("/clientes/{codigo}/spc")
def situacao(req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_pode_abrir_clientes)):
    return _situacao(req, "spc_ultima", codigo)


@rotas.post("/clientes/{codigo}/spc")
def consultar(d: Pedido, req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_pode_abrir_clientes)):
    return _consultar(req, "spc_consultar_cliente", codigo, d)


# ---------------------------------------------------------------- lead (OpenBot)
@rotas.get("/leads/{lid}/spc")
def situacao_lead(req: Request, lid: int = Path(ge=1, le=10**12), u: dict = Depends(exigir_tela("oportunidades"))):
    return _situacao(req, "spc_ultima_lead", lid)


@rotas.post("/leads/{lid}/spc")
def consultar_lead(d: Pedido, req: Request, lid: int = Path(ge=1, le=10**12),
                   u: dict = Depends(exigir_tela("oportunidades"))):
    return _consultar(req, "spc_consultar_lead", lid, d)
