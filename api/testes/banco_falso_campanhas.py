"""Campanhas e metas de exemplo para o banco simulado (por cima de banco_falso_clientes)."""
import json
from datetime import date, timedelta

import banco_falso as bf
import banco_falso_clientes as bc
from kairos.banco import ErroCRM

HOJE = date.today()
PRODUTOS = [
    {"codigo": "RCO-12060C", "descricao": "Resistência coleira cerâmica 120 x 60 mm 1500 W", "grupo": "Resistências coleira", "unidade": "PC"},
    {"codigo": "RCO-20080C", "descricao": "Resistência coleira cerâmica 200 x 80 mm 3000 W", "grupo": "Resistências coleira", "unidade": "PC"},
    {"codigo": "RC-1260", "descricao": "Resistência cartucho 1/2 pol x 60 mm 400 W 220 V", "grupo": "Resistências cartucho", "unidade": "PC"},
    {"codigo": "TP-J300", "descricao": "Termopar tipo J com cabo 3 m", "grupo": "Sensores", "unidade": "PC"},
]
CAMPANHAS = {1: {"id": 1, "nome": "Coleiras cerâmicas - novembro", "descricao": "Reposição para injetoras de plástico.",
                 "inicio": (HOJE.replace(day=1)).isoformat(), "fim": (HOJE + timedelta(days=21)).isoformat(),
                 "meta_valor": 120000.0, "produtos": [], "grupos": ["Resistências coleira"], "categorias": ["plastico"],
                 "sem_compra_dias": None, "incluir_oportunidades": True, "ativa": True}}
METAS = {(3, HOJE.replace(day=1).isoformat()): 60000.0}
VENDEDORES = [(3, "BEATRIZ MOURA"), (4, "DIEGO PRADO"), (6, "LIVIA TORRES")]


def _situacao(cp):
    if not cp["ativa"]:
        return "cancelada"
    return "futura" if HOJE.isoformat() < cp["inicio"] else "encerrada" if HOJE.isoformat() > cp["fim"] else "vigente"


def _resumo(cp, u):
    eu = u["perfil"] == "vendedor"
    return cp | {"situacao": _situacao(cp), "realizado": 73400.0, "meu_realizado": 28100.0 if eu else None,
                 "dias_restantes": max((date.fromisoformat(cp["fim"]) - HOJE).days, 0)}


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if funcao == "campanhas_listar":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        return [_resumo(c, u) for c in CAMPANHAS.values() if c["ativa"] or u["perfil"] == "gestor"]
    if funcao == "campanha_abrir":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        cp = CAMPANHAS.get(v["i"])
        if not cp or (not cp["ativa"] and u["perfil"] != "gestor"):
            raise ErroCRM("Campanha não encontrada.")
        gestor = u["perfil"] == "gestor"
        por_vend = [{"id": 3, "nome": "BEATRIZ MOURA", "valor": 28100.0, "clientes": 4},
                    {"id": 4, "nome": "DIEGO PRADO", "valor": 25300.0, "clientes": 3},
                    {"id": 6, "nome": "LIVIA TORRES", "valor": 20000.0, "clientes": 2}]
        if not gestor:
            por_vend = [x if x["id"] == 3 else {"id": x["id"], "nome": x["nome"]} for x in por_vend]
        return _resumo(cp, u) | {
            "produtos_nomes": [{"codigo": c, "descricao": next(p["descricao"] for p in PRODUTOS if p["codigo"] == c)}
                               for c in cp["produtos"]],
            "por_vendedor": por_vend,
            "por_produto": [{"produto": "RCO-12060C", "descricao": PRODUTOS[0]["descricao"], "quantidade": 48, "valor": 41200.0},
                            {"produto": "RCO-20080C", "descricao": PRODUTOS[1]["descricao"], "quantidade": 22, "valor": 32200.0}],
            "publico": [{"codigo": 555937, "nome": "BRISA FORTE COMPRESSORES LTDA", "categoria": "plastico",
                         "ultima_compra": "2026-09-02", "valor_24m": 61900.0, "vendedor": "BEATRIZ MOURA",
                         "oportunidade": False, "comprou": 12400.0, "contatado_em": "2026-11-04T10:12:00-03:00"},
                        {"codigo": 700101, "nome": "PLASTICOS SERRA DOURADA LTDA", "categoria": "plastico",
                         "ultima_compra": "2026-09-02", "valor_24m": 148000.0, "vendedor": None,
                         "oportunidade": True, "comprou": None, "contatado_em": None}]}
    if funcao == "campanha_salvar":
        bf.CHAMADAS.append(funcao)
        if bf._u(token)["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        d = json.loads(v["d"])
        cid = v["i"] or max(CAMPANHAS) + 1
        CAMPANHAS[cid] = d | {"id": cid, "ativa": True}
        return cid
    if funcao == "campanha_cancelar":
        bf.CHAMADAS.append(funcao)
        if bf._u(token)["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        CAMPANHAS[v["i"]]["ativa"] = False
        return None
    if funcao == "produtos_buscar":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        b = (v["b"] or "").lower()
        return [x for x in PRODUTOS if not b or b in (x["codigo"] + x["descricao"] + x["grupo"]).lower()]
    if funcao == "produto_grupos":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        return sorted({x["grupo"] for x in PRODUTOS})
    if funcao == "metas_listar":
        bf.CHAMADAS.append(funcao)
        if bf._u(token)["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        mes = v["m"].isoformat()
        ant = (v["m"].replace(day=1) - timedelta(days=1)).replace(day=1).isoformat()
        return [{"vendedor_id": i, "nome": n, "meta": METAS.get((i, mes)), "meta_mes_anterior": METAS.get((i, ant), 55000.0),
                 "realizado_mes": 30500.0 + i * 3000, "media_3m": 52000.0 + i * 1000} for i, n in VENDEDORES]
    if funcao == "meta_definir":
        bf.CHAMADAS.append(funcao)
        if bf._u(token)["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        chave = (v["v"], v["m"].isoformat())
        if v["x"] is None:
            METAS.pop(chave, None)
        else:
            METAS[chave] = float(v["x"])
        return None
    return bc.chamar(funcao, token, **p)


def instalar():
    """Liga o banco simulado em TODAS as rotas."""
    import kairos.rotas.campanhas as ca
    import kairos.rotas.clientes as cl
    import kairos.rotas.oportunidades as op
    import kairos.rotas.painel as pn
    import kairos.rotas.sessao as ss
    import kairos.rotas.vendas as vd
    for m in (ca, cl, op, pn, ss, vd):
        m.chamar = chamar
