"""Carteira e ficha do cliente (crm.carteira, crm.cliente_abrir, registrar contato, usar contato da Receita).

Quem pode ver cada cliente é decidido no banco (vendedor: só a carteira dele e as oportunidades; gestor: todos).
Aqui só acrescentamos o que a tela usa: prioridade sugerida e etiquetas.
Erros do banco viram resposta em principal.py (400; sessão expirada, 401).
"""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from herdado import ia, regras

from ..banco import ErroCRM, chamar, erro_http, juntos
from .sessao import exigir_tela, usuario_logado

rotas = APIRouter(prefix="/api", tags=["clientes"])

# mesmos valores que o banco aceita (e que o site mostra) — usados também nos leads e nas campanhas
Canal = Literal["Telefone", "WhatsApp", "E-mail", "Visita"]
Resultado = Literal["Não atendeu", "Contato errado", "Sem interesse agora", "Interessado", "Pedido fechado"]
Ramo = Literal["geral", "plastico", "borracha", "alimenticio"]
TELAS_CLIENTE = ("carteira", "oportunidades", "contatos", "campanhas", "ultimas", "dashboard")


def _herdado(c: dict) -> bool:
    return bool(c.get("vendedor_anterior")) and "não está mais" in (c.get("motivo_atribuicao") or "")


def _receita_sugere(c: dict) -> bool:
    return bool(c.get("email_receita") or c.get("telefone_receita"))


def enriquecer(c: dict) -> dict:
    """Prioridade (0-100), etiquetas e marcas usadas nos filtros. Não expõe nada além do que o banco já mandou."""
    c["prioridade"], c["motivo_prioridade"] = ia.prioridade(c)
    problemas, alertas = c.get("problemas") or [], c.get("alertas") or []
    hoje = date.today().isoformat()
    etq = [{"texto": c.get("status") or "Novo", "tom": "cinza"}]
    if c.get("categoria") in regras.INDUSTRIAS:
        etq.append({"texto": regras.CATEGORIAS[c["categoria"]], "tom": "azul"})
    if problemas:
        etq.append({"texto": "Contato a revisar", "tom": "laranja"})
    if _herdado(c):
        etq.append({"texto": "Herdado", "tom": "roxo"})
    if any("recuperação" in a for a in alertas):
        etq.append({"texto": "Risco de crédito", "tom": "vermelho"})
    if _receita_sugere(c):
        etq.append({"texto": "Contato na Receita", "tom": "azul"})
    situacao = c.get("situacao_receita")
    if situacao and situacao.lower() != "ativa":
        etq.append({"texto": f"Receita: {situacao}", "tom": "vermelho"})
    c["etiquetas"] = etq
    c["retorno_vencido"] = bool(c.get("proximo_contato")) and str(c["proximo_contato"])[:10] <= hoje
    c["marcas"] = {
        "novo": c.get("status") == "Novo",
        "retorno": c["retorno_vencido"],
        "parado90": (c.get("dias_sem_comprar") or 0) > 90,
        "revisar": bool(problemas),
        "receita": _receita_sugere(c),
    }
    return c


def somar_indicacao(c: dict) -> dict:
    """Cliente sem vendedor que o OpenBot indicou (lead com o mesmo CNPJ): +10 na prioridade (lista e ficha)."""
    c["prioridade"] = min(100, c["prioridade"] + 10)
    c["motivo_prioridade"] = "; ".join(x for x in (c.get("motivo_prioridade"), "indicado pelo OpenBot") if x)
    return c


def _pode_abrir_clientes(u: dict = Depends(usuario_logado)) -> dict:
    if not any(t in (u.get("telas") or []) for t in TELAS_CLIENTE):
        raise HTTPException(403, "Você não tem acesso a clientes.")
    return u


# ---------------------------------------------------------------- carteira
@rotas.get("/carteira")
def carteira(req: Request, vendedor_id: int | None = Query(None, ge=1), u: dict = Depends(exigir_tela("carteira"))):
    lista = chamar("carteira", req.state.token, v=("BIGINT", vendedor_id)) or []
    return sorted((enriquecer(c) for c in lista), key=lambda c: (-c["prioridade"], c["nome"]))


# ---------------------------------------------------------------- ficha
def _abrir(token: str, codigo: int) -> dict:
    try:
        return chamar("cliente_abrir", token, c=("BIGINT", codigo))
    except ErroCRM as e:
        raise erro_http(e, 404) from None


def _indicacoes(token: str, codigo: int) -> list:
    """Indicações do OpenBot (mesmo CNPJ); sem a migração 023, a ficha só fica sem elas."""
    try:
        return chamar("cliente_indicacoes", token, c=("BIGINT", codigo)) or []
    except ErroCRM:
        return []


@rotas.get("/clientes/{codigo}")
def ficha(req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_pode_abrir_clientes)):
    t = req.state.token
    f, indicacoes = juntos(lambda: _abrir(t, codigo), lambda: _indicacoes(t, codigo))   # as duas ao mesmo tempo
    enriquecer(f["cliente"])
    f["cliente"]["socios"] = f["cliente"].get("socios") or []
    f["indicacoes"] = indicacoes
    if indicacoes and f["cliente"].get("oportunidade"):   # igual à lista de Oportunidades
        somar_indicacao(f["cliente"])
    return f


class Contato(BaseModel):
    canal: Canal
    resultado: Resultado
    obs: str | None = Field(None, max_length=4000)
    telefone: str | None = Field(None, max_length=40)    # None = mantém; "" = apaga
    email: str | None = Field(None, max_length=120)
    proximo: date | None = None
    campanha_id: int | None = Field(None, ge=1)


def _email_ok(email: str) -> bool:
    email = email.strip()
    return not email or ("@" in email and "." in email.split("@")[-1] and " " not in email and len(email) <= 120)


@rotas.post("/clientes/{codigo}/contato")
def registrar_contato(dados: Contato, req: Request, codigo: int = Path(ge=1, le=10**12),
                      u: dict = Depends(_pode_abrir_clientes)):
    if dados.proximo and dados.proximo < date.today():
        raise HTTPException(400, "A data do próximo contato já passou.")
    if dados.email and not _email_ok(dados.email):
        raise HTTPException(400, "E-mail inválido.")
    return chamar("cliente_registrar_contato", req.state.token, c=("BIGINT", codigo), ca=("TEXT", dados.canal),
                  r=("TEXT", dados.resultado), o=("TEXT", dados.obs), t=("TEXT", dados.telefone),
                  e=("TEXT", dados.email), p=("DATE", dados.proximo), cp=("BIGINT", dados.campanha_id))


class UsarReceita(BaseModel):
    email: bool = False
    telefone: bool = False


@rotas.post("/clientes/{codigo}/usar-receita")
def usar_receita(dados: UsarReceita, req: Request, codigo: int = Path(ge=1, le=10**12),
                 u: dict = Depends(_pode_abrir_clientes)):
    if not (dados.email or dados.telefone):
        raise HTTPException(400, "Marque o e-mail e/ou o telefone que quer usar.")
    chamar("cliente_usar_receita", req.state.token, c=("BIGINT", codigo), e=("BOOLEAN", dados.email),
           t=("BOOLEAN", dados.telefone))
    return {"ok": True}
