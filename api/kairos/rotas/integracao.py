"""Entrada para outros sistemas (ex.: OpenBot): enviar leads de prospecção e consultar o andamento deles.

Autenticação: cabeçalho  Authorization: Bearer kai_...  (chave gerada pelo admin em Usuários e acessos).
Estas rotas NUNCA usam o cookie da sessão: sem a chave, nada passa (por isso não precisam do X-Kairos).
Cada chave tem as suas permissões (escolhidas pelo admin): "leads" = enviar leads; "consulta" = consultar os
leads da aba Oportunidades (só leitura). Nenhuma abre telas ou lê a carteira. O banco confere a chave e a
permissão de novo (crm._integracao_chave) e é ele que cruza cada lead com os clientes do ERP.

    GET  /api/integracao/ping    a chave vale?                      -> {"ok": true, "nome": "OpenBot", "escopos": [...]}
    POST /api/integracao/leads   {"rodada": "...", "leads": [...]}  -> situação de cada lead          (permissão "leads")
    GET  /api/integracao/leads   ?situacao=&status=&desde=&...      -> leads e o andamento de cada um (permissão "consulta")
    GET  /api/integracao/whatsapp/contatos  ?origem=&situacao=&...  -> pessoas com WhatsApp (permissão "whatsapp")
    POST /api/integracao/whatsapp/eventos   {"eventos": [...]}      -> envios e SAIR na ficha (permissão "whatsapp")
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import receita_leads
from ..banco import ErroCRM, SemPermissao, SessaoExpirada, chamar
from ..seguranca import Limite, ip_cliente

log = logging.getLogger("kairos.integracao")
rotas = APIRouter(prefix="/api/integracao", tags=["integração"])

FORMATO_CHAVE = re.compile(r"^kai_[0-9a-f]{48}$")
LIMITE_PEDIDOS_IP = Limite(60, 60)               # pedidos por minuto
LIMITE_CHAVE_ERRADA_IP = Limite(10, 15 * 60)     # chaves erradas: depois de 10 em 15 min, o IP espera
_NEGADA = "Chave de acesso inválida ou cancelada."
BRASILIA = timezone(timedelta(hours=-3))   # sem horário de verão desde 2019


def _recusar(ip: str, motivo: str):
    LIMITE_CHAVE_ERRADA_IP.permitir(ip)   # conta a tentativa errada
    log.warning("integração: chave recusada (%s) ip=%s", motivo, ip)
    raise HTTPException(401, _NEGADA, headers={"WWW-Authenticate": "Bearer"})


def chave_do_pedido(req: Request, authorization: str = Header("")) -> str:
    ip = ip_cliente(req)
    if LIMITE_CHAVE_ERRADA_IP.esgotado(ip) or not LIMITE_PEDIDOS_IP.permitir(ip):
        raise HTTPException(429, "Muitos pedidos. Espere alguns minutos.", headers={"Retry-After": "60"})
    tipo, _, chave = authorization.strip().partition(" ")
    chave = chave.strip()
    if tipo.lower() != "bearer" or not FORMATO_CHAVE.match(chave):
        _recusar(ip, "formato")
    req.state.ip = ip
    return chave


def _chamar(req: Request, funcao: str, chave: str, **p):
    try:
        return chamar(funcao, None, k=("TEXT", chave), **p)
    except SessaoExpirada:
        _recusar(req.state.ip, "banco")
    except SemPermissao as e:   # chave certa, sem a permissão: não conta como tentativa errada
        raise HTTPException(403, str(e)) from None
    except ErroCRM as e:
        raise HTTPException(400, str(e)) from None


class Lead(BaseModel):
    """Um lead. Campos a mais são ignorados (o agente pode mandar o que tiver)."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    nome: str = Field(min_length=2, max_length=150)
    cnpj: str | None = Field(None, max_length=30)
    telefones: list[str] = Field(default_factory=list, max_length=10)
    telefone: str | None = Field(None, max_length=200)   # aceita também um texto só, ex.: "(16) 4000-1006 / (16) 99007-1008"
    cidade: str | None = Field(None, max_length=80)
    uf: str | None = Field(None, max_length=2)
    nota: int | None = Field(None, ge=1, le=5)
    oferta: str | None = Field(None, max_length=500)
    observacao: str | None = Field(None, max_length=2000)

    def para_banco(self) -> dict:
        fones = [f for f in self.telefones if f and len(f) <= 40]
        if self.telefone:
            fones += [p.strip() for p in re.split(r"[/;,|\n]| e | ou ", self.telefone) if p.strip()]
        d = self.model_dump(exclude={"telefone", "telefones"}, exclude_none=True)
        return d | {"telefones": fones[:10]}


class Lote(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    rodada: str | None = Field(None, max_length=80)
    leads: list[Lead] = Field(min_length=1, max_length=100)


@rotas.get("/ping")
def ping(req: Request, chave: str = Depends(chave_do_pedido)):
    return _chamar(req, "integracao_conferir", chave)


@rotas.post("/leads")
def receber_leads(lote: Lote, req: Request, fundo: BackgroundTasks, chave: str = Depends(chave_do_pedido)):
    dados = {"rodada": lote.rodada, "leads": [x.para_banco() for x in lote.leads]}
    r = _chamar(req, "leads_receber", chave, d=("JSONB", json.dumps(dados, ensure_ascii=False)))
    if any(x.get("cnpj") for x in r.get("leads") or []):
        fundo.add_task(receita_leads.consultar_pendentes)   # Receita dos que têm CNPJ, depois de responder
    log.info("integração: %s lead(s) recebidos (%s novos, %s atualizados, %s com erro)",
             r.get("recebidos"), r.get("criados"), r.get("atualizados"), len(r.get("erros") or []))
    return r


class Filtros(BaseModel):
    """Filtros da consulta (todos opcionais). Sem nenhum: os 100 leads da aba que mudaram por último."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    situacao: Literal["todas", "novo", "cliente_ativo", "cliente_inativo", "provavel_cliente", "descartados",
                      "tudo"] = "todas"
    status: Literal["Novo", "Em contato", "Em negociação", "Sem interesse", "Contato a revisar", "Convertido"] | None = None
    origem: str | None = Field(None, max_length=60)
    rodada: str | None = Field(None, max_length=80)
    cnpj: str | None = Field(None, max_length=30)
    busca: str | None = Field(None, max_length=100)
    desde: datetime | None = None     # só o que mudou desde então (para buscar só as novidades)
    limite: int = Field(100, ge=1, le=500)
    pagina: int = Field(1, ge=1, le=10_000)

    @field_validator("desde")
    @classmethod
    def _fuso(cls, v: datetime | None):
        return v.replace(tzinfo=BRASILIA) if v and v.tzinfo is None else v   # sem fuso: horário de Brasília


@rotas.get("/leads")
def consultar_leads(f: Annotated[Filtros, Query()], req: Request, chave: str = Depends(chave_do_pedido)):
    """Leads da aba Oportunidades e o andamento de cada um (status, com quem está, contatos, descarte)."""
    return _chamar(req, "leads_consultar", chave, f=("JSONB", f.model_dump_json(exclude_none=True)))


# ------------------------------------------------------------- kairos AWH (WhatsApp), permissão "whatsapp"

class FiltrosWhatsapp(BaseModel):
    """Quem vai para a campanha do AWH: pessoas de contato marcadas com WhatsApp (e que não pediram para sair)."""
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    origem: Literal["todos", "clientes", "leads"] = "todos"
    situacao: Literal["todas", "ativos", "inativos"] = "todas"
    vendedor: str | None = Field(None, max_length=100)
    status: str | None = Field(None, max_length=40)
    busca: str | None = Field(None, max_length=100)
    limite: int = Field(2000, ge=1, le=5000)
    pagina: int = Field(1, ge=1, le=10_000)


class EventoWhatsapp(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=80)          # id do AWH: reenviar o mesmo evento não duplica
    ref: str = Field(pattern=r"^pessoa:[0-9]{1,18}$")
    tipo: Literal["enviado", "descadastro"]
    em: datetime | None = None
    campanha: str | None = Field(None, max_length=120)

    @field_validator("em")
    @classmethod
    def _fuso(cls, v: datetime | None):
        return v.replace(tzinfo=BRASILIA) if v and v.tzinfo is None else v


class LoteWhatsapp(BaseModel):
    model_config = ConfigDict(extra="ignore")
    eventos: list[EventoWhatsapp] = Field(min_length=1, max_length=500)


@rotas.get("/whatsapp/contatos")
def whatsapp_contatos(f: Annotated[FiltrosWhatsapp, Query()], req: Request, chave: str = Depends(chave_do_pedido)):
    """Pessoas de contato com WhatsApp (clientes e leads), para o público das campanhas do kairos AWH."""
    return _chamar(req, "whatsapp_contatos", chave, f=("JSONB", f.model_dump_json(exclude_none=True)))


@rotas.post("/whatsapp/eventos")
def whatsapp_eventos(lote: LoteWhatsapp, req: Request, chave: str = Depends(chave_do_pedido)):
    """Mensagens enviadas e pedidos de SAIR: viram contatos "WhatsApp" na ficha do cliente ou do lead."""
    r = _chamar(req, "whatsapp_registrar", chave, d=("JSONB", lote.model_dump_json()))
    log.info("integração whatsapp: %s evento(s) registrados, %s repetidos, %s ignorados",
             r.get("registrados"), r.get("repetidos"), len(r.get("ignorados") or []))
    return r
