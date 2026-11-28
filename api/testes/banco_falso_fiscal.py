"""Módulo fiscal no banco simulado (migração 031) + uma calculadora FALSA no formato da real.

A calculadora falsa responde só o necessário para os testes e a demonstração, com as mesmas chaves da
calculadora da Receita (conferidas na versão 1.6.1): 2026 = CBS 0,9% e IBS 0,1%; a partir de 2027 usa as
alíquotas informadas e marca CALCULO_SIMULADO; cClassTrib 200035 com NCM 85168090 dá o erro REG-011.
"""
import json
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

import banco_falso as bf
from kairos.banco import ErroCRM

TELAS_FISCAIS = ["fiscal_simulador", "fiscal_classificacao"]
bf.USUARIOS["fiscal"] = {"id": 30, "login": "fiscal", "nome": "Fábio Fiscal", "senha": "Fiscal-Demo-2026",
                         "perfil": "gestor", "nome_perfil": "Fiscal", "cor_perfil": "#0F766E", "foto": None,
                         "telas": TELAS_FISCAIS, "trocar_senha": False}
bf.USUARIOS["financeiro"] = {"id": 31, "login": "financeiro", "nome": "Fernanda Financeiro", "senha": "Financ-Demo-2026",
                             "perfil": "gestor", "nome_perfil": "Financeiro", "cor_perfil": "#B45309", "foto": None,
                             "telas": ["dashboard", "fiscal_simulador"], "trocar_senha": False}

PRODUTOS = {
    "RC-100": {"codigo": "RC-100", "descricao": "RESISTENCIA COLEIRA MICA 100X40 220V 300W", "grupo": "COLEIRAS", "unidade": "UN"},
    "RC-150": {"codigo": "RC-150", "descricao": "RESISTENCIA COLEIRA CERAMICA 150X60 380V 1200W", "grupo": "COLEIRAS", "unidade": "UN"},
    "RT-08": {"codigo": "RT-08", "descricao": "RESISTENCIA TUBULAR 8MM 500MM 1000W", "grupo": "TUBULARES", "unidade": "UN"},
    "CT-01": {"codigo": "CT-01", "descricao": "CONTROLADOR DE TEMPERATURA DIGITAL", "grupo": "CONTROLE", "unidade": "UN"},
    "SV-INST": {"codigo": "SV-INST", "descricao": "SERVICO DE INSTALACAO", "grupo": "SERVICOS", "unidade": "H"},
}
CLASSIF: dict[str, dict] = {}   # produto -> classificação
CALCULOS: list[dict] = []


def _exigir(token, *telas):
    u = bf._u(token)
    if not any(t in u["telas"] for t in telas):
        raise ErroCRM("Seu acesso não inclui o módulo fiscal. Fale com o administrador.")
    return u


def _json(p: dict) -> dict:
    f = CLASSIF.get(p["codigo"])
    base = {"ncm": None, "nbs": None, "cst": None, "cclass_trib": None, "regime": "padrao", "obs": None,
            "status": "sem_classificacao", "validado_por": None, "validado_em": None, "atualizado_por": None,
            "atualizado_em": None}
    return dict(p) | base | (f or {})


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if not funcao.startswith("fiscal_"):
        return PROXIMO[0](funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    if funcao == "fiscal_produtos_listar":
        _exigir(token, *TELAS_FISCAIS)
        todos = [_json(x) for x in sorted(PRODUTOS.values(), key=lambda x: x["descricao"])]
        busca = (v["b"] or "").lower()
        lista = [x for x in todos if (v["s"] == "todos" or (v["s"] == "validado") == (x["status"] == "validado"))
                 and (not busca or busca in json.dumps(x, ensure_ascii=False).lower())]
        return {"contagem": {"todos": len(todos), "validado": sum(x["status"] == "validado" for x in todos),
                             "pendente": sum(x["status"] != "validado" for x in todos)}, "produtos": lista}
    if funcao == "fiscal_produto_salvar":
        u = _exigir(token, "fiscal_classificacao")
        if v["c"] not in PRODUTOS:
            raise ErroCRM("Produto não encontrado.")
        d = json.loads(v["d"])
        antes = CLASSIF.get(v["c"]) or {}
        chaves = ("ncm", "nbs", "cst", "cclass_trib", "regime")
        mudou = any(antes.get(k) != d.get(k) for k in chaves)
        CLASSIF[v["c"]] = {k: d.get(k) for k in (*chaves, "obs")} | {
            "status": "pendente" if mudou or not antes else antes["status"],
            "validado_por": None if mudou else antes.get("validado_por"), "atualizado_por": u["nome"],
            "atualizado_em": datetime.now(timezone.utc).isoformat()}
        return _json(PRODUTOS[v["c"]])
    if funcao == "fiscal_produto_validar":
        u = _exigir(token, "fiscal_classificacao")
        f = CLASSIF.get(v["c"])
        if not f or not f.get("cst") or not f.get("cclass_trib") or not (f.get("ncm") or f.get("nbs")):
            raise ErroCRM("Preencha NCM (ou NBS), CST e classificação tributária antes de validar.")
        f.update(status="validado", validado_por=u["nome"], validado_em=datetime.now(timezone.utc).isoformat())
        return _json(PRODUTOS[v["c"]])
    if funcao == "fiscal_calculo_salvar":
        u = _exigir(token, "fiscal_simulador")
        d = json.loads(v["d"])
        if not d.get("versao_calculadora"):
            raise ErroCRM("Versão da calculadora não informada.")
        CALCULOS.append(d | {"id": len(CALCULOS) + 1, "por": u["nome"],
                             "criado_em": datetime.now(timezone.utc).isoformat()})
        return len(CALCULOS)
    if funcao == "fiscal_calculos_listar":
        _exigir(token, "fiscal_simulador")
        return [{k: c.get(k) for k in ("id", "criado_em", "tipo", "titulo", "por", "valor_base", "valor_cbs", "valor_ibs",
                                       "valor_is", "valor_total_tributos", "itens_com_erro", "versao_calculadora")}
                | {"itens": len(c["entrada"].get("itens") or [])} for c in reversed(CALCULOS)]
    if funcao == "fiscal_calculo_abrir":
        _exigir(token, "fiscal_simulador")
        c = next((c for c in CALCULOS if c["id"] == v["i"]), None)
        if not c:
            raise ErroCRM("Cálculo não encontrado.")
        return dict(c)
    raise AssertionError(funcao)


PROXIMO = [bf.chamar]


def instalar(proximo=None):
    """Liga o módulo fiscal no banco simulado. proximo: o chamar() das outras funções (o banco simulado em uso)."""
    from kairos.fiscal import rotas as fr
    PROXIMO[0] = proximo or PROXIMO[0]
    fr.chamar = chamar
    for login in ("admin",):
        if login in bf.USUARIOS and "fiscal_simulador" not in bf.USUARIOS[login]["telas"]:
            bf.USUARIOS[login]["telas"] = bf.USUARIOS[login]["telas"] + TELAS_FISCAIS


# ---------------------------------------------------------------- calculadora falsa (HTTP)
CENT = Decimal("0.01")
VERSAO = {"versaoApp": "1.6.1", "descricaoVersaoApp": "1.6.1", "versaoDb": "V0059",
          "descricaoVersaoDb": "Habilitação de 820 para NFSe.", "dataVersaoDb": "2026-09-30", "ambiente": "offline"}
SITUACOES = [
    {"id": 1, "codigo": "000", "descricao": "Tributação integral", "classificacoesTributarias": [
        {"codigo": "000001", "descricao": "Situações tributadas integralmente pelo IBS e CBS."}]},
    {"id": 6, "codigo": "200", "descricao": "Alíquota reduzida", "classificacoesTributarias": [
        {"codigo": "200035", "descricao": "Fornecimento dos produtos de higiene pessoal e limpeza (Anexo VIII)"}]},
]
FUNDAMENTOS = [{"codigoClassificacaoTributaria": "000001", "textoCurto": "LC 214/2025", "texto": "Regra Geral",
                 "referenciaNormativa": "LIVRO I \\n\\nDO IBS E DA CBS"}]


class _Resp:
    def __init__(self, status, corpo, cab=None):
        self.status_code, self._corpo, self.headers = status, corpo, cab or {}
        self.text = json.dumps(corpo, ensure_ascii=False)

    def json(self):
        return self._corpo


FALHAR = {"rede": False}   # testes: simula a calculadora fora do ar
PEDIDOS: list[dict] = []


def _grupo(base: Decimal, p: Decimal, ali: str, val: str):
    v = (base * p / 100).quantize(CENT, ROUND_HALF_UP)
    return {ali: f"{p:.2f}", val: f"{v:.2f}",
            "memoriaCalculo": f"Operação de consumo com enquadramento legal em LC 214/2025. A base de cálculo utilizada é de R$ {base}, com alíquota de {p}%."}, v


def requisicao_falsa(metodo, url, params=None, json=None, timeout=None, headers=None):  # noqa: A002
    import requests
    if FALHAR["rede"]:
        raise requests.ConnectionError("calculadora fora")
    caminho = url.split("/calculadora/", 1)[1]
    PEDIDOS.append({"metodo": metodo, "caminho": caminho, "params": params, "json": json})
    if caminho == "dados-abertos/versao":
        return _Resp(200, VERSAO)
    if caminho == "dados-abertos/situacoes-tributarias/cbs-ibs":
        return _Resp(200, SITUACOES)
    if caminho.startswith("dados-abertos/classificacoes-tributarias/cbs-ibs/class-trib/"):
        c = caminho.rsplit("/", 1)[1]
        return _Resp(200, {"codigo": c, "descricao": "Situações tributadas integralmente pelo IBS e CBS.",
                           "descricaoTratamentoTributario": "Tributação integral", "nomenclatura": "NBS ou NCM",
                           "indicaApropriacaoCreditoAdquirenteCbs": False})
    if caminho == "dados-abertos/fundamentacoes-legais":
        return _Resp(200, FUNDAMENTOS)
    if caminho == "dados-abertos/ncm":
        if params["ncm"] == "85168090":
            return _Resp(200, {"tributadoPeloImpostoSeletivo": False, "capitulo": "Máquinas, aparelhos e materiais elétricos",
                               "posicao": "Aquecedores elétricos de água", "descricao": "Outras resistências de aquecimento"})
        return _Resp(404, {"title": "NCM não encontrada", "detail": f"NCM {params['ncm']} não encontrada"})
    if caminho == "dados-abertos/classificacoes-tributarias/ncm-aplicavel":
        return _Resp(200, {"valido": not (params["cClassTrib"] == "200035" and params["ncm"] == "85168090")})
    if caminho == "dados-abertos/ufs":
        return _Resp(200, [{"sigla": "SP", "nome": "SÃO PAULO", "codigo": 35}, {"sigla": "RS", "nome": "RIO GRANDE DO SUL", "codigo": 43}])
    if caminho == "dados-abertos/ufs/municipios":
        return _Resp(200, [{"codigo": 3509502, "nome": "Campinas"}, {"codigo": 3550308, "nome": "São Paulo"}])
    if caminho == "observabilidade/regime-geral":
        return _calcular(json)
    return _Resp(404, {"title": "Não encontrado"})


def _calcular(op):
    ano = int(op["dhFatoGerador"][:4])
    objetos, tc, tu, tm, tb = [], Decimal(0), Decimal(0), Decimal(0), Decimal(0)
    simulado = False
    for i, it in enumerate(op["itens"]):
        if it["cClassTrib"] == "200035" and it.get("ncm") == "85168090":
            objetos.append({"nObj": it["numero"], "estadoItem": "INCONSISTENCIA_ENTRADA", "erros": [{
                "code": "REG-011", "title": "NCM não vinculada", "pointer": f"#/itens/{i}/ncm",
                "detail": f"NCM de código {it['ncm']} não vinculada à Classificação Tributária de código 200035 (CBS e IBS)"}]})
            continue
        al = it.get("aliquotasNominais")
        if ano >= 2027 and not al:
            objetos.append({"nObj": it["numero"], "estadoItem": "INCONSISTENCIA_ENTRADA", "erros": [{
                "code": "REG-037", "title": "Alíquotas nominais não informadas", "detail": "informe as alíquotas"}]})
            continue
        pc, pu, pm = (Decimal(str(al["cbs"])), Decimal(str(al["ibsEstadual"])), Decimal(str(al["ibsMunicipal"]))) if al \
            else (Decimal("0.9"), Decimal("0.1"), Decimal(0))
        simulado = simulado or bool(al)
        base = Decimal(str(it["baseCalculo"]))
        gc, vc = _grupo(base, pc, "pCBS", "vCBS")
        gu, vu = _grupo(base, pu, "pIBSUF", "vIBSUF")
        gm, vm = _grupo(base, pm, "pIBSMun", "vIBSMun")
        objetos.append({"nObj": it["numero"], "estadoItem": "CALCULO_SIMULADO" if al else "CALCULADO",
                        "tribCalc": {"IBSCBS": {"CST": it["cst"], "cClassTrib": it["cClassTrib"], "gIBSCBS": {
                            "vBC": f"{base:.2f}", "gIBSUF": gu, "gIBSMun": gm, "vIBS": f"{vu + vm:.2f}", "gCBS": gc}}}})
        tc, tu, tm, tb = tc + vc, tu + vu, tm + vm, tb + base
    total = {"tribCalc": {"IBSCBSTot": {"vBCIBSCBS": f"{tb:.2f}", "gIBS": {"vIBS": f"{tu + tm:.2f}"},
                                        "gCBS": {"vCBS": f"{tc:.2f}"}}}}
    return _Resp(200, {"objetos": objetos, "total": total}, {"x-warning-dados-simulados": "6"} if simulado else {})
