"""Oportunidades (clientes sem vendedor + leads do OpenBot) e Contatos (as que o vendedor marcou).

Regras do banco: o primeiro vendedor que registra contato fica marcado; os colegas não registram mais.
O gestor libera a marcação ou passa o cliente para a carteira de um vendedor.

Na aba Geral entram também os leads do OpenBot (ou importados), na mesma lista:
- lead com o MESMO CNPJ de um cliente sem vendedor não vira linha nova: vira a "indicação" desse cliente
  (etiqueta na linha, +10 na prioridade e o bloco na ficha);
- lead com o CNPJ de um cliente que já tem vendedor fica só na ficha desse cliente (já tem dono);
- os outros (sem cadastro ou "provável cliente") entram como linha própria, na ordem da nota do Qualificador.
Filtro da última compra (só na Geral): 1 ano, 2 anos, 3 anos, mais de 3 anos (o banco separa os clientes em
faixas, cada um numa só) e "Sem registro" (os leads que viraram linha própria).

Erros do banco viram resposta em principal.py (400; sessão expirada, 401): aqui só se trata o que muda isso.
"""
import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from herdado.regras import INDUSTRIAS

from .. import receita_leads
from ..banco import ErroCRM, SessaoExpirada, chamar, erro_http, juntos
from .clientes import Canal, Ramo, Resultado, enriquecer, somar_indicacao
from .integracao import Lote
from .sessao import exigir_tela, usuario_logado

rotas = APIRouter(prefix="/api", tags=["oportunidades"])

Categoria = Literal["todas", "industrias", "plastico", "borracha", "alimenticio"]
Situacao = Literal["todas", "livres", "minhas", "com_contato", "descartados"]
# última compra do cliente (faixas do banco, crm._faixa_compra); sem_registro = os leads do OpenBot (sem cadastro)
Periodo = Literal["todas", "ano1", "ano2", "ano3", "mais3", "sem_registro"]
NOTA_PRIORIDADE = {5: 85, 4: 70, 3: 55, 2: 40, 1: 25}   # nota do Qualificador -> mesma escala da prioridade dos clientes


def _gestor(u: dict = Depends(usuario_logado)) -> dict:
    """Liberar marcação e passar cliente: gestor com a tela Oportunidades ou Carteiras."""
    if u.get("perfil") != "gestor" or not {"oportunidades", "carteira"} & set(u.get("telas") or []):
        raise HTTPException(403, "Só o gestor pode fazer isso.")
    return u


def _leads(token: str, situacao: str, busca: str | None) -> list[dict] | None:
    """Leads visíveis para a pessoa; None = servidor sem as migrações 021/022 (fica só o ERP)."""
    try:
        return chamar("leads_listar", token, s=("TEXT", situacao), b=("TEXT", busca), l=("INTEGER", 1000))["itens"]
    except SessaoExpirada:
        raise
    except ErroCRM:
        return None


def _no_ramo(lead: dict, categoria: str) -> bool:
    ramo = lead.get("categoria") or "geral"
    return categoria == "todas" or (categoria == "industrias" and ramo in INDUSTRIAS) or ramo == categoria


def _com_dono(lead: dict) -> bool:
    return bool(lead["contato_feito_por"] or lead["vendedor_id"] or (lead["cliente"] or {}).get("vendedor_id"))


def _situacao_lead(lead: dict, situacao: str, u: dict) -> bool:
    if situacao == "livres":
        return not _com_dono(lead)
    if situacao == "minhas":
        return lead["contato_feito_por"] == u.get("id") or (
            bool(lead["vendedor_id"]) and lead["vendedor_id"] == u.get("vendedor_id"))
    if situacao == "com_contato":
        return bool(lead["contato_feito_por"] or lead["vendedor_id"])
    return True


def _linha_lead(lead: dict) -> dict:
    nota = lead.get("nota")
    return lead | {"tipo": "lead", "prioridade": NOTA_PRIORIDADE.get(nota, 50),
                   "motivo_prioridade": f"nota {nota} do Qualificador" if nota else "sem nota do Qualificador"}


def _indicacao(lead: dict) -> dict:
    return {"lead_id": lead["id"], "origem": lead["origem"], "rodada": lead["rodada"], "nota": lead["nota"],
            "oferta": lead["oferta"]}


@rotas.get("/oportunidades")
def oportunidades(req: Request, categoria: Categoria = "todas", situacao: Situacao = "todas",
                  busca: str = Query("", max_length=80), periodo: Periodo = "todas",
                  u: dict = Depends(exigir_tela("oportunidades"))):
    t = req.state.token
    b = busca.strip() or None
    if situacao == "descartados":   # só leads (o gestor restaura de lá)
        if u.get("perfil") != "gestor":
            raise HTTPException(403, "Só o gestor vê os descartados.")
        descartados = chamar("leads_listar", t, s=("TEXT", "descartados"), b=("TEXT", b), l=("INTEGER", 300))["itens"]
        return {"contagem": {}, "itens": [_linha_lead(x) for x in descartados]}

    # clientes do ERP e leads ao mesmo tempo (cada consulta na sua conexão): espera a mais demorada, não a soma.
    # Leads: todos para contar (como as contagens do banco, valem para as duas abas) e marcar indicações;
    # como linha, filtrados pela busca e pelo ramo (o ramo vem do CNAE da Receita ou do gestor)
    r, todos, com_busca = juntos(
        lambda: chamar("oportunidades", t, c=("TEXT", categoria), b=("TEXT", b), s=("TEXT", situacao),
                       l=("INTEGER", 1000), p=("TEXT", periodo)),
        lambda: _leads(t, "todas", None),
        lambda: _leads(t, "todas", b) if b else None,
    )
    clientes = r.get("itens") or []
    contagem = r.get("contagem") or {}
    achados = [x for x in ((com_busca if b else todos) or []) if _no_ramo(x, categoria)]
    indicacoes = {x["cliente"]["codigo"]: x for x in sorted(todos or [], key=lambda x: x["recebido_em"])
                  if x["correspondencia"] == "cnpj" and x["cliente"]}
    proprios = [x for x in todos or [] if x["correspondencia"] != "cnpj"]   # viram linha própria

    for c in clientes:
        enriquecer(c)
        c["tipo"] = "cliente"
        c["minha"] = c.get("contato_feito_por") == u.get("id")
        ind = indicacoes.get(c["codigo"])
        if ind:
            c["indicacao"] = _indicacao(ind)
            somar_indicacao(c)
    linhas = [_linha_lead(x) for x in achados
              if x["correspondencia"] != "cnpj" and _situacao_lead(x, situacao, u)]

    if todos is not None:
        contagem = contagem | {
            "todas": contagem.get("todas", 0) + len(proprios),
            "livres": contagem.get("livres", 0) + sum(not _com_dono(x) for x in proprios),
            "minhas": contagem.get("minhas", 0) + sum(_situacao_lead(x, "minhas", u) for x in proprios),
            "com_contato": contagem.get("com_contato", 0) + sum(_situacao_lead(x, "com_contato", u) for x in proprios),
            "sem_registro": len(proprios),
            "industrias": contagem.get("industrias", 0) + sum(_no_ramo(x, "industrias") for x in proprios),
            **{k: contagem.get(k, 0) + sum(_no_ramo(x, k) for x in proprios) for k in INDUSTRIAS},
        }
    # faixa de ano: só os clientes daquela faixa (o banco já filtrou); "Sem registro": só os leads
    itens = clientes + linhas if periodo == "todas" else linhas if periodo == "sem_registro" else clientes
    # quem já tem dono vai para o fim; o resto pela prioridade (o anel de cada linha)
    itens.sort(key=lambda x: (bool(x.get("contato_feito_por") or (x["tipo"] == "lead" and _com_dono(x))),
                              -x["prioridade"]))
    # a tela pagina (20 por página, até 200); o banco entrega até 1.000 clientes, mais os leads
    return {"contagem": contagem, "itens": itens[:2000], "leads": todos is not None}


@rotas.post("/clientes/{codigo}/liberar")
def liberar(req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_gestor)):
    chamar("oportunidade_desmarcar", req.state.token, c=("BIGINT", codigo))
    return {"ok": True}


class Passar(BaseModel):
    vendedor_id: int = Field(ge=1)


@rotas.post("/clientes/{codigo}/passar")
def passar(dados: Passar, req: Request, codigo: int = Path(ge=1, le=10**12), u: dict = Depends(_gestor)):
    chamar("cliente_atribuir", req.state.token, c=("BIGINT", codigo), v=("BIGINT", dados.vendedor_id))
    return {"ok": True}


# ---------------------------------------------------------------- leads (OpenBot / importação)
SituacaoLead = Literal["todas", "novo", "cliente_ativo", "cliente_inativo", "provavel_cliente", "descartados"]


def _c(funcao, req: Request, **p):
    """Lead que a pessoa não pode ver (ou que não existe): 404."""
    try:
        return chamar(funcao, req.state.token, **p)
    except ErroCRM as e:
        raise erro_http(e, 404 if "não encontrado" in str(e) else 400) from None


@rotas.get("/leads")
def leads(req: Request, situacao: SituacaoLead = "todas", busca: str = Query("", max_length=80),
          u: dict = Depends(exigir_tela("oportunidades"))):
    """Leads de prospecção vindos de outros sistemas (OpenBot), já cruzados com os clientes do ERP.
    O site usa a lista de Oportunidades; esta rota fica para conferir os leads por situação (e para os testes)."""
    return _c("leads_listar", req, s=("TEXT", situacao), b=("TEXT", busca.strip() or None), l=("INTEGER", 300))


@rotas.get("/leads/{lid}")
def lead(req: Request, lid: int = Path(ge=1), u: dict = Depends(exigir_tela("oportunidades"))):
    """Ficha do lead (com a mesma prioridade que ele tem na lista de Oportunidades)."""
    f = _c("lead_abrir", req, i=("BIGINT", lid))
    p = _linha_lead(f)
    return f | {"prioridade": p["prioridade"], "motivo_prioridade": p["motivo_prioridade"]}


class ContatoLead(BaseModel):
    canal: Canal
    resultado: Resultado
    obs: str | None = Field(None, max_length=4000)
    proximo: date | None = None


@rotas.post("/leads/{lid}/contato")
def lead_contato(d: ContatoLead, req: Request, lid: int = Path(ge=1), u: dict = Depends(exigir_tela("oportunidades"))):
    return _c("lead_registrar_contato", req, i=("BIGINT", lid), c=("TEXT", d.canal), r=("TEXT", d.resultado),
              o=("TEXT", d.obs), p=("DATE", d.proximo))


@rotas.post("/leads/importar")
def leads_importar(lote: Lote, req: Request, fundo: BackgroundTasks, u: dict = Depends(_gestor)):
    """O gestor cola o resultado do Qualificador (mesmo formato da integração do OpenBot)."""
    dados = {"rodada": lote.rodada, "leads": [x.para_banco() for x in lote.leads]}
    r = _c("leads_importar", req, d=("JSONB", json.dumps(dados, ensure_ascii=False)))
    if any(x.get("cnpj") for x in r.get("leads") or []):
        fundo.add_task(receita_leads.consultar_pendentes)
    return r


@rotas.post("/leads/{lid}/receita")
def lead_receita(req: Request, lid: int = Path(ge=1), u: dict = Depends(_gestor)):
    """Gestor: "Consultar de novo" na ficha do lead (Receita Federal pela OpenCNPJ)."""
    lead = _c("lead_abrir", req, i=("BIGINT", lid))
    if not lead.get("cnpj"):
        raise HTTPException(400, "Este lead não tem CNPJ.")
    try:
        dados = receita_leads.consultar(lead["cnpj"])
    except receita_leads.LimiteAPI:
        raise HTTPException(429, "A consulta da Receita pediu para esperar. Tente de novo em alguns minutos.") from None
    if dados is None:
        raise HTTPException(503, "A consulta da Receita está fora do ar. Tente mais tarde.")
    _c("lead_receita_atualizar", req, i=("BIGINT", lid), d=("JSONB", json.dumps(dados, ensure_ascii=False)))
    return _c("lead_abrir", req, i=("BIGINT", lid))


class RamoLead(BaseModel):
    categoria: Ramo | None = None   # None = pelo CNAE


@rotas.post("/leads/{lid}/ramo")
def lead_ramo(d: RamoLead, req: Request, lid: int = Path(ge=1), u: dict = Depends(_gestor)):
    _c("lead_definir_categoria", req, i=("BIGINT", lid), c=("TEXT", d.categoria))
    return {"ok": True}


@rotas.post("/leads/{lid}/liberar")
def lead_liberar(req: Request, lid: int = Path(ge=1), u: dict = Depends(_gestor)):
    _c("lead_liberar", req, i=("BIGINT", lid))
    return {"ok": True}


class PassarLead(BaseModel):
    vendedor_id: int | None = Field(None, ge=1)   # None = devolve (fica livre)


@rotas.post("/leads/{lid}/passar")
def lead_passar(d: PassarLead, req: Request, lid: int = Path(ge=1), u: dict = Depends(_gestor)):
    _c("lead_passar", req, i=("BIGINT", lid), v=("BIGINT", d.vendedor_id))
    return {"ok": True}


class Descarte(BaseModel):
    motivo: str = Field(min_length=2, max_length=300)


@rotas.post("/leads/{lid}/descartar")
def lead_descartar(d: Descarte, req: Request, lid: int = Path(ge=1), u: dict = Depends(_gestor)):
    _c("lead_descartar", req, i=("BIGINT", lid), m=("TEXT", d.motivo.strip()))
    return {"ok": True}


@rotas.post("/leads/{lid}/restaurar")
def lead_restaurar(req: Request, lid: int = Path(ge=1), u: dict = Depends(_gestor)):
    _c("lead_restaurar", req, i=("BIGINT", lid))
    return {"ok": True}


@rotas.get("/contatos")
def contatos(req: Request, u: dict = Depends(exigir_tela("contatos"))):
    return [enriquecer(c) for c in chamar("contatos_listar", req.state.token) or []]
