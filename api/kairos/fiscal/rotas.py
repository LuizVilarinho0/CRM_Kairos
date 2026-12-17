"""Rotas do módulo fiscal: /api/fiscal/...

Permissões (telas do perfil, em Usuários e acessos):
  fiscal_simulador      simulador de operação, preço/margem, memória de cálculo e histórico
  fiscal_classificacao  editar e validar a classificação fiscal dos produtos
  ver a classificação: qualquer uma das duas (o simulador usa a lista de produtos)
  detalhes da versão da calculadora: admin (tela "usuarios")
O banco confere as mesmas regras de novo (migração 031).
"""
import csv
import io
import json
import logging
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator

from ..banco import chamar
from ..rotas.sessao import exigir_tela, usuario_logado
from . import calculadora as calc

log = logging.getLogger("kairos.fiscal")
rotas = APIRouter(prefix="/api/fiscal", tags=["fiscal"])

TELAS_FISCAIS = ("fiscal_simulador", "fiscal_classificacao")
CENTAVO = Decimal("0.01")


def _fiscal(u: dict = Depends(usuario_logado)) -> dict:
    if not any(t in (u.get("telas") or []) for t in TELAS_FISCAIS):
        raise HTTPException(403, "Seu acesso não inclui o módulo fiscal.")
    return u


def _calc(f, *a, **k):
    """Chama a calculadora; fora do ar / não configurada vira 503 com a mensagem pronta."""
    try:
        return f(*a, **k)
    except calc.NaoEncontrado as e:
        raise HTTPException(404, str(e)) from None
    except calc.ErroCalculadora as e:
        raise HTTPException(503 if str(e) in (calc.FORA_DO_AR, calc.NAO_CONFIGURADA) else 400, str(e)) from None


def _hoje() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- status
@rotas.get("/status")
def status(u: dict = Depends(_fiscal)):
    """Todos do módulo veem se está no ar; a versão em detalhe é do admin."""
    s = calc.status()
    if "usuarios" not in (u.get("telas") or []):
        return {"configurada": s["configurada"], "online": s["online"], "erro": s.get("erro")}
    return s


# ---------------------------------------------------------------- tabelas oficiais
@rotas.get("/tabelas/cst")
def tabela_cst(data: date | None = None, u: dict = Depends(_fiscal)):
    lista = _calc(calc.situacoes, (data or date.today()).isoformat())
    return [{"codigo": s.get("codigo"), "descricao": s.get("descricao"),
             "classificacoes": [{"codigo": c.get("codigo"), "descricao": c.get("descricao")}
                                for c in s.get("classificacoesTributarias") or []]}
            for s in lista or []]


@rotas.get("/tabelas/classificacao/{cclass}")
def tabela_classificacao(cclass: str = Path(pattern=r"^\d{6}$"), data: date | None = None, u: dict = Depends(_fiscal)):
    d = (data or date.today()).isoformat()
    c = _calc(calc.classificacao, cclass, d)
    return {"codigo": c.get("codigo"), "descricao": c.get("descricao"),
            "tratamento": c.get("descricaoTratamentoTributario"), "nomenclatura": c.get("nomenclatura"),
            "reducao_cbs": c.get("percentualReducaoCbs"), "reducao_ibs_uf": c.get("percentualReducaoIbsUf"),
            "reducao_ibs_mun": c.get("percentualReducaoIbsMun"),
            "credito_adquirente": bool(c.get("indicaApropriacaoCreditoAdquirenteCbs")
                                       or c.get("indicaApropriacaoCreditoAdquirenteIbs")),
            "base_legal": _calc(calc.base_legal, cclass, d)}


@rotas.get("/tabelas/ncm/{codigo}")
def tabela_ncm(codigo: str = Path(pattern=r"^\d{8}$"), data: date | None = None,
               cclass: str | None = Query(None, pattern=r"^\d{6}$"), u: dict = Depends(_fiscal)):
    d = (data or date.today()).isoformat()
    n = _calc(calc.ncm, codigo, d)
    if not n:
        raise HTTPException(404, f"NCM {codigo} não encontrado na tabela oficial.")
    out = {"ncm": codigo, "descricao": n.get("descricao") or n.get("subitem") or n.get("item") or n.get("posicao"),
           "capitulo": n.get("capitulo"), "posicao": n.get("posicao"),
           "imposto_seletivo": bool(n.get("tributadoPeloImpostoSeletivo"))}
    if cclass:
        out["combina_com_classificacao"] = _calc(calc.ncm_aplicavel, cclass, codigo, d)
    return out


@rotas.get("/tabelas/ufs")
def tabela_ufs(u: dict = Depends(_fiscal)):
    return [{"sigla": x.get("sigla"), "nome": x.get("nome"), "codigo": x.get("codigo")} for x in _calc(calc.ufs) or []]


@rotas.get("/tabelas/municipios")
def tabela_municipios(uf: str = Query(pattern=r"^[A-Z]{2}$"), u: dict = Depends(_fiscal)):
    return _calc(calc.municipios, uf)


# ---------------------------------------------------------------- classificação dos produtos
@rotas.get("/produtos")
def produtos(req: Request, busca: str = Query("", max_length=100),
             status: Literal["todos", "pendente", "validado"] = "todos", u: dict = Depends(_fiscal)):
    # a tela pagina (20 por página, até 200); o banco entrega até 1.000 produtos
    return chamar("fiscal_produtos_listar", req.state.token, b=("TEXT", busca.strip() or None), s=("TEXT", status),
                  l=("INTEGER", 1000))


class Classificacao(BaseModel):
    ncm: str | None = Field(None, pattern=r"^\d{8}$")
    nbs: str | None = Field(None, pattern=r"^\d{9}$")
    cst: str | None = Field(None, pattern=r"^\d{3}$")
    cclass_trib: str | None = Field(None, pattern=r"^\d{6}$")
    regime: Literal["padrao", "reduzido", "isento", "outro"] = "padrao"
    obs: str | None = Field(None, max_length=1000)


@rotas.post("/produtos/{codigo}")
def produto_salvar(d: Classificacao, req: Request, codigo: str = Path(min_length=1, max_length=60),
                   u: dict = Depends(exigir_tela("fiscal_classificacao"))):
    p = chamar("fiscal_produto_salvar", req.state.token, c=("TEXT", codigo), d=("JSONB", d.model_dump_json()))
    # aviso (não bloqueia): o NCM combina com a classificação? Só se a calculadora estiver no ar.
    aviso = None
    if d.ncm and d.cclass_trib and calc.configurada():
        try:
            if calc.ncm_aplicavel(d.cclass_trib, d.ncm, _hoje()) is False:
                aviso = (f"Atenção: pela tabela oficial, o NCM {d.ncm} não se aplica à classificação {d.cclass_trib}. "
                         "Confira antes de validar.")
        except calc.ErroCalculadora:
            aviso = "Não deu para conferir NCM × classificação agora (calculadora fora do ar)."
    return {"produto": p, "aviso": aviso}


@rotas.post("/produtos/{codigo}/validar")
def produto_validar(req: Request, codigo: str = Path(min_length=1, max_length=60),
                    u: dict = Depends(exigir_tela("fiscal_classificacao"))):
    return chamar("fiscal_produto_validar", req.state.token, c=("TEXT", codigo))


# ---------------------------------------------------------------- simulador
class Aliquotas(BaseModel):
    """Alíquotas nominais em % (obrigatórias a partir de 2027: a calculadora ainda não tem as oficiais)."""
    cbs: Decimal = Field(ge=0, le=100, decimal_places=4)
    ibs_uf: Decimal = Field(ge=0, le=100, decimal_places=4)
    ibs_mun: Decimal = Field(ge=0, le=100, decimal_places=4)


class ItemSim(BaseModel):
    produto_codigo: str | None = Field(None, max_length=60)
    descricao: str = Field(min_length=1, max_length=200)
    ncm: str | None = Field(None, pattern=r"^\d{8}$")
    nbs: str | None = Field(None, pattern=r"^\d{9}$")
    cst: str = Field(pattern=r"^\d{3}$")
    cclass_trib: str = Field(pattern=r"^\d{6}$")
    quantidade: Decimal = Field(gt=0, le=Decimal("99999999999"), decimal_places=4)
    unidade: str | None = Field(None, max_length=6)
    valor_unitario: Decimal | None = Field(None, ge=0, le=Decimal("9999999999999"), decimal_places=4)
    custo_unitario: Decimal | None = Field(None, ge=0, le=Decimal("9999999999999"), decimal_places=4)

    @model_validator(mode="after")
    def _nomenclatura(self):
        if bool(self.ncm) == bool(self.nbs):
            raise ValueError("informe o NCM (mercadoria) ou a NBS (serviço)")
        return self


class Simulacao(BaseModel):
    titulo: str | None = Field(None, max_length=150)
    data: date
    uf: str = Field(pattern=r"^[A-Z]{2}$")
    municipio: int = Field(ge=1000000, le=9999999)
    tipo_cliente: Literal["PJ", "PF"] = "PJ"
    modo: Literal["valor", "margem"] = "valor"
    margem: Decimal | None = Field(None, ge=0, lt=95, decimal_places=2)   # % sobre o preço sem tributos
    aliquotas: Aliquotas | None = None
    itens: list[ItemSim] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _regras(self):
        if not date(2026, 1, 1) <= self.data <= date(2033, 12, 31):
            raise ValueError("a data precisa estar entre 2026 e 2033 (transição da reforma)")
        if self.data.year >= 2027 and not self.aliquotas:
            raise ValueError("a partir de 2027 informe as alíquotas de CBS e IBS")
        if self.data.year < 2027:
            self.aliquotas = None   # a calculadora proíbe alíquotas informadas em 2026
        for i in self.itens:
            if self.modo == "valor" and i.valor_unitario is None:
                raise ValueError(f"informe o valor unitário de {i.descricao}")
            if self.modo == "margem" and i.custo_unitario is None:
                raise ValueError(f"informe o custo unitário de {i.descricao}")
        if self.modo == "margem" and self.margem is None:
            raise ValueError("informe a margem desejada")
        return self


def _d(v) -> Decimal:
    try:
        return Decimal(str(v or "0"))
    except Exception:  # noqa: BLE001
        return Decimal(0)


def _base_item(s: Simulacao, i: ItemSim) -> tuple[Decimal, Decimal]:
    """(preço unitário sem tributos, base de cálculo do item). Na margem: preço = custo / (1 - margem)."""
    if s.modo == "margem":
        unit = (i.custo_unitario / (1 - s.margem / 100))
    else:
        unit = i.valor_unitario
    return unit.quantize(Decimal("0.0001"), ROUND_HALF_UP), (unit * i.quantidade).quantize(CENTAVO, ROUND_HALF_UP)


def _operacao(s: Simulacao) -> dict:
    itens = []
    for n, i in enumerate(s.itens, start=1):
        _unit, base = _base_item(s, i)
        it = {"numero": n, "cst": i.cst, "cClassTrib": i.cclass_trib, "baseCalculo": float(base),
              "quantidade": float(i.quantidade), "unidade": (i.unidade or "UN").upper()[:6]}
        it["ncm" if i.ncm else "nbs"] = i.ncm or i.nbs
        if s.aliquotas:
            it["aliquotasNominais"] = {"cbs": float(s.aliquotas.cbs), "ibsEstadual": float(s.aliquotas.ibs_uf),
                                       "ibsMunicipal": float(s.aliquotas.ibs_mun)}
        itens.append(it)
    return {"id": uuid.uuid4().hex, "versao": "1.0.0", "dhFatoGerador": f"{s.data.isoformat()}T12:00:00-03:00",
            "municipio": s.municipio, "uf": s.uf, "itens": itens}


def _grupo(g: dict | None, aliq: str, valor: str) -> dict | None:
    if not isinstance(g, dict):
        return None
    red = g.get("gRed") or {}
    return {"aliquota": g.get(aliq), "aliquota_efetiva": red.get("pAliqEfet"), "reducao": red.get("pRedAliq"),
            "valor": g.get(valor), "memoria": g.get("memoriaCalculo")}


def _ler_item(obj: dict, item: ItemSim, unit: Decimal, base: Decimal, data: str) -> dict:
    trib = obj.get("tribCalc") or {}
    ib = (trib.get("IBSCBS") or {}).get("gIBSCBS") or {}
    isel = trib.get("IS") or {}
    out = {"numero": obj.get("nObj"), "descricao": item.descricao, "produto_codigo": item.produto_codigo,
           "ncm": item.ncm, "nbs": item.nbs, "cst": item.cst, "cclass_trib": item.cclass_trib,
           "quantidade": str(item.quantidade), "unidade": item.unidade, "preco_unitario": str(unit),
           "base": str(base), "estado": obj.get("estadoItem"),
           "cbs": _grupo(ib.get("gCBS"), "pCBS", "vCBS"), "ibs_uf": _grupo(ib.get("gIBSUF"), "pIBSUF", "vIBSUF"),
           "ibs_mun": _grupo(ib.get("gIBSMun"), "pIBSMun", "vIBSMun"), "ibs": ib.get("vIBS"),
           "is": isel.get("vIS") or ((isel.get("gIS") or {}).get("vIS") if isinstance(isel.get("gIS"), dict) else None),
           "memoria_is": isel.get("memoriaCalculo"),
           "erros": [{"codigo": e.get("code"), "titulo": e.get("title"), "detalhe": e.get("detail")}
                     for e in obj.get("erros") or []]}
    if out["estado"] in ("CALCULADO", "CALCULO_SIMULADO"):
        try:
            out["base_legal"] = calc.base_legal(item.cclass_trib, data)
        except calc.ErroCalculadora:
            out["base_legal"] = None
    tributos = _d((out["cbs"] or {}).get("valor")) + _d(out["ibs"]) + _d(out["is"])
    out["tributos"] = str(tributos.quantize(CENTAVO))
    out["preco_final"] = str((base + tributos).quantize(CENTAVO)) if not out["erros"] else None
    return out


def _resumo(s: Simulacao, resposta: dict, simulado: bool) -> dict:
    data = s.data.isoformat()
    objetos = {o.get("nObj"): o for o in resposta.get("objetos") or [] if isinstance(o, dict)}
    itens = []
    for n, i in enumerate(s.itens, start=1):
        unit, base = _base_item(s, i)
        itens.append(_ler_item(objetos.get(n) or {"nObj": n, "estadoItem": "FALHA_TECNICA",
                                                   "erros": [{"title": "Sem resposta da calculadora para o item"}]},
                               i, unit, base, data))
    tot = (resposta.get("total") or {}).get("tribCalc") or {}
    ibscbs = tot.get("IBSCBSTot") or {}
    cbs = _d((ibscbs.get("gCBS") or {}).get("vCBS"))
    ibs = _d((ibscbs.get("gIBS") or {}).get("vIBS"))
    is_ = _d((tot.get("ISTot") or {}).get("vIS"))
    ok = [x for x in itens if not x["erros"]]
    base = sum((_d(x["base"]) for x in ok), Decimal(0))
    tributos = cbs + ibs + is_
    credito = (cbs + ibs) if s.tipo_cliente == "PJ" else Decimal(0)
    return {"itens": itens, "simulado": simulado, "itens_com_erro": len(itens) - len(ok),
            "totais": {"base": str(base.quantize(CENTAVO)), "cbs": str(cbs.quantize(CENTAVO)),
                       "ibs": str(ibs.quantize(CENTAVO)), "is": str(is_.quantize(CENTAVO)),
                       "tributos": str(tributos.quantize(CENTAVO)),
                       "preco_final": str((base + tributos).quantize(CENTAVO)),
                       # cliente PJ no regime regular pode tomar crédito de CBS/IBS (não do IS)
                       "custo_liquido_cliente": str((base + tributos - credito).quantize(CENTAVO))
                       if s.tipo_cliente == "PJ" else None}}


@rotas.post("/simular")
def simular(s: Simulacao, req: Request, u: dict = Depends(exigir_tela("fiscal_simulador"))):
    op = _operacao(s)
    resposta, simulado = _calc(calc.calcular, op)
    versao = _calc(calc.versao_texto)
    r = _resumo(s, resposta, simulado or s.data.year >= 2027)
    entrada = json.loads(s.model_dump_json()) | {"operacao_enviada": op}
    t = r["totais"]
    cid = chamar("fiscal_calculo_salvar", req.state.token, d=("JSONB", json.dumps({
        "tipo": "simulacao", "titulo": s.titulo, "entrada": entrada,
        "resposta": {"calculadora": resposta, "resumo": r},
        "valor_base": t["base"], "valor_cbs": t["cbs"], "valor_ibs": t["ibs"], "valor_is": t["is"],
        "valor_total_tributos": t["tributos"], "itens_com_erro": r["itens_com_erro"],
        "versao_calculadora": versao}, ensure_ascii=False)))
    return {"id": cid, "versao_calculadora": versao, **r}


# ---------------------------------------------------------------- histórico
@rotas.get("/calculos")
def calculos(req: Request, u: dict = Depends(exigir_tela("fiscal_simulador"))):
    return chamar("fiscal_calculos_listar", req.state.token, l=("INTEGER", 200))


def _abrir(req: Request, cid: int) -> dict:
    c = chamar("fiscal_calculo_abrir", req.state.token, i=("BIGINT", cid))
    resumo = (c.get("resposta") or {}).get("resumo") or {}
    return {k: v for k, v in c.items() if k != "resposta"} | {
        "itens": resumo.get("itens", []), "totais": resumo.get("totais", {}), "simulado": resumo.get("simulado"),
        "resposta_calculadora": (c.get("resposta") or {}).get("calculadora")}


@rotas.get("/calculos/{cid}")
def calculo(req: Request, cid: int = Path(ge=1), u: dict = Depends(exigir_tela("fiscal_simulador"))):
    return _abrir(req, cid)


def _br(v) -> str:
    return "" if v in (None, "") else f"{_d(v):.2f}".replace(".", ",")


@rotas.get("/calculos/{cid}/csv")
def calculo_csv(req: Request, cid: int = Path(ge=1), u: dict = Depends(exigir_tela("fiscal_simulador"))):
    c = _abrir(req, cid)
    e = c.get("entrada") or {}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Cálculo", c["id"], "Data do fato gerador", e.get("data"), "UF", e.get("uf"), "Município", e.get("municipio")])
    w.writerow(["Versão da calculadora", c.get("versao_calculadora"), "Feito por", c.get("por"), "Em", c.get("criado_em")])
    if c.get("simulado"):
        w.writerow(["ATENÇÃO", "Cálculo SIMULADO (alíquotas informadas; não oficiais). Validar com o contador."])
    w.writerow([])
    w.writerow(["Item", "Descrição", "NCM/NBS", "CST", "cClassTrib", "Quantidade", "Preço unitário", "Base",
                "CBS %", "CBS R$", "IBS UF %", "IBS UF R$", "IBS Mun %", "IBS Mun R$", "IS R$", "Tributos",
                "Preço final", "Situação", "Erros"])
    for i in c.get("itens", []):
        cbs, uf, mun = i.get("cbs") or {}, i.get("ibs_uf") or {}, i.get("ibs_mun") or {}
        w.writerow([i.get("numero"), i.get("descricao"), i.get("ncm") or i.get("nbs"), i.get("cst"), i.get("cclass_trib"),
                    str(i.get("quantidade", "")).replace(".", ","), _br(i.get("preco_unitario")), _br(i.get("base")),
                    cbs.get("aliquota_efetiva") or cbs.get("aliquota"), _br(cbs.get("valor")),
                    uf.get("aliquota_efetiva") or uf.get("aliquota"), _br(uf.get("valor")),
                    mun.get("aliquota_efetiva") or mun.get("aliquota"), _br(mun.get("valor")), _br(i.get("is")),
                    _br(i.get("tributos")), _br(i.get("preco_final")), i.get("estado"),
                    " | ".join(f"{x.get('codigo')}: {x.get('detalhe')}" for x in i.get("erros") or [])])
    t = c.get("totais") or {}
    w.writerow([])
    w.writerow(["Totais", "", "", "", "", "", "", _br(t.get("base")), "", _br(t.get("cbs")), "", "", "", _br(t.get("ibs")),
                _br(t.get("is")), _br(t.get("tributos")), _br(t.get("preco_final"))])
    nome = f"calculo-fiscal-{c['id']}.csv"
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})
