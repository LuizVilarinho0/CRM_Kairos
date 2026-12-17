"""Clientes de exemplo para o banco simulado (carteira e ficha)."""
from datetime import date, timedelta

import banco_falso as bf
from kairos.banco import ErroCRM


def _cli(codigo, nome, **x):
    base = {"codigo": codigo, "nome": nome, "documento": "12.345.678/0001-90", "tipo_doc": "CNPJ",
            "telefone": "(11) 4002-8922", "email": "compras@cliente.exemplo", "status": "Cliente ativo",
            "problemas": [], "alertas": [], "categoria": "geral", "cidade_uf": "SÃO PAULO/SP",
            "cadastrado_em": "2019-03-12", "ultima_compra": "2026-09-02", "dias_sem_comprar": 68,
            "valor_ultima_compra": 4380.0, "compras_12m": 7, "valor_12m": 38250.0, "valor_24m": 61900.0,
            "vendedor": "BEATRIZ MOURA", "vendedor_id": 3, "oportunidade": False, "proximo_contato": None,
            "responsavel": "Otávio Nunes (Sócio-Administrador)",
            "cnae": "22.29-3-99 Fabricação de artefatos de material plástico",
            "situacao_receita": "ATIVA", "email_receita": None, "telefone_receita": None,
            "motivo_atribuicao": "Vendedor do cadastro no ERP", "vendedor_anterior": None, "contato_origem": None,
            "socios": [{"nome": "Otávio Nunes", "qualificacao": "Sócio-Administrador"}]}
    return base | x


SEM_051 = [False]   # teste: simula o banco antes da migração 051
ULTIMAS_PEDIDOS = []   # (por página, quantos pulou) de cada consulta de Últimas vendas
CLIENTES = {c["codigo"]: c for c in [
    _cli(555937, "BRISA FORTE COMPRESSORES LTDA", categoria="plastico", proximo_contato=date.today().isoformat(),
         status="Em negociação"),
    _cli(679547, "COMPANHIA PAULISTA DE FUNDIDOS LTDA", dias_sem_comprar=142, ultima_compra="2026-06-20",
         valor_12m=91200.0, email_receita="financeiro@cpfundidos.exemplo", telefone_receita="(11) 4000-1002"),
    _cli(625871, "MARCELO ANTUNES PIRES", tipo_doc="CPF", documento="123.456.789-09", telefone=None,
         problemas=["Sem telefone"], dias_sem_comprar=None, ultima_compra=None, valor_12m=0, compras_12m=0,
         status="Novo", responsavel=None, cnae=None, situacao_receita=None, socios=[]),
    _cli(512300, "ALIMENTOS CAMPO CLARO S.A.", categoria="alimenticio", alertas=["Empresa em recuperação judicial"],
         vendedor_anterior="JOÃO PEDRO", motivo_atribuicao="JOÃO PEDRO não está mais na empresa",
         dias_sem_comprar=21),
]}
_OP = {"vendedor": None, "vendedor_id": None, "oportunidade": True, "status": "Novo", "contato_feito_por": None,
       "contato_feito_por_nome": None, "contato_feito_em": None, "motivo_atribuicao": "Sem vendedor no ERP"}
OPORTUNIDADES = {c["codigo"]: c for c in [
    _cli(700101, "PLASTICOS SERRA DOURADA LTDA", categoria="plastico", valor_24m=148000.0, **_OP),
    _cli(700102, "BORRACHAS MORRO ALTO EIRELI", categoria="borracha", dias_sem_comprar=410,
         ultima_compra=(date.today() - timedelta(days=410)).isoformat(), **_OP),
    _cli(700103, "METALURGICA MONTE ACO LTDA", vendedor_anterior="JOÃO PEDRO", dias_sem_comprar=900,
         ultima_compra=(date.today() - timedelta(days=900)).isoformat(),
         **(_OP | {"motivo_atribuicao": "JOÃO PEDRO não está mais na empresa"})),
    _cli(700104, "LATICINIOS VARGEM CLARA LTDA", categoria="alimenticio",
         **(_OP | {"contato_feito_por": 2, "contato_feito_por_nome": "Beatriz Moura",
                   "contato_feito_em": date.today().isoformat() + "T09:30:00-03:00",
                   "proximo_contato": date.today().isoformat()})),
    _cli(700105, "INDUSTRIA DE EMBALAGENS PRIMOR", categoria="plastico",
         **(_OP | {"contato_feito_por": 9, "contato_feito_por_nome": "Diego Prado",
                   "contato_feito_em": "2026-11-02T15:00:00-03:00"})),
]}
def faixa_compra(c) -> str:
    """crm._faixa_compra: última compra em faixas de 1 ano (sem compra = mais de 3 anos)."""
    if not c["ultima_compra"]:
        return "mais3"
    d, hoje = date.fromisoformat(c["ultima_compra"]), date.today()
    for anos, faixa in ((1, "ano1"), (2, "ano2"), (3, "ano3")):
        try:
            limite = hoje.replace(year=hoje.year - anos)
        except ValueError:   # 29/02
            limite = hoje.replace(year=hoje.year - anos, day=28)
        if d > limite:
            return faixa
    return "mais3"


HISTORICO = {555937: [{"id": 1, "em": "2026-11-04T10:12:00-03:00", "autor": "Beatriz", "canal": "Telefone",
                       "resultado": "Interessado", "obs": "Pediu orçamento de 20 resistências cartucho.",
                       "campanha": None}]}


def _ficha(codigo):
    c = CLIENTES.get(codigo) or OPORTUNIDADES.get(codigo)
    if not c:
        raise ErroCRM("Cliente não encontrado ou fora da sua carteira.")
    compras = [] if not c["ultima_compra"] else [
        {"id": 90, "numero": "NF-4471", "emitido_em": c["ultima_compra"], "valor_total": 4380.0,
         "vendedor": c["vendedor"],
         "itens": [{"produto": "RC-1260", "descricao": "Resistência cartucho 1/2 pol x 60 mm 400 W 220 V",
                    "quantidade": 20, "valor_total": 2400.0},
                   {"produto": "TP-J300", "descricao": "Termopar tipo J com cabo 3 m", "quantidade": 12,
                    "valor_total": 1980.0}]},
        {"id": 88, "numero": "NF-4302", "emitido_em": "2026-07-14", "valor_total": 9120.0, "vendedor": c["vendedor"],
         "itens": [{"produto": "RCO-8060M", "descricao": "Resistência coleira mica 80 x 60 mm 450 W",
                    "quantidade": 24, "valor_total": 9120.0}]}]
    return {"cliente": dict(c), "acesso": {"pode": True, "marca": c["oportunidade"], "motivo": None},
            "historico": HISTORICO.get(codigo, []), "compras": compras,
            "em_aberto": [{"id": 77, "tipo": "orcamento", "numero": "ORC-5120", "emitido_em": "2026-11-03",
                           "valor_total": 12850.5}] if codigo == 555937 else [],
            "campanhas": [{"id": 1, "nome": "Coleiras cerâmicas - novembro"}]}


# ---------------------------------------------------------------- consulta SPC (migrações 002 e 028)
PODE_SPC = {"admin", "helena", "beatriz"}   # quem tem pode_consultar_spc
SPC_CONSULTAS = []                # linhas de crm.spc_consultas
SPC_LIMITE = 100


def _spc_json(x):
    return {k: x.get(k) for k in ("consulta_id", "em", "origem", "status", "score", "telefone", "email", "erro",
                                  "detalhes", "resposta", "tipo", "por")} | {"faixa": None,
                                                                           "simulado": x["origem"] == "simulado"}


def _spc(funcao, token, v):
    u = bf._u(token) if funcao != "spc_concluir" else None
    if funcao == "spc_uso_mes":
        return {"pode": u["login"] in PODE_SPC, "usadas": sum(1 for x in SPC_CONSULTAS if x["origem"] == "spc"),
                "limite": SPC_LIMITE, "cache_dias": 30}
    if u and u["login"] not in PODE_SPC:
        raise ErroCRM("Você não tem autorização para consultar o SPC. Fale com o gestor.")
    if funcao == "spc_ultima":
        c = CLIENTES.get(v["c"])
        if not c:
            raise ErroCRM("Cliente não encontrado ou fora da sua carteira.")
        return spc_ultima(("cliente", v["c"]))
    if funcao == "spc_consultar_cliente":
        c = CLIENTES.get(v["c"])
        if not c:
            raise ErroCRM("Cliente não encontrado ou fora da sua carteira.")
        if c["tipo_doc"] not in ("CPF", "CNPJ"):
            raise ErroCRM("O cliente está sem CPF/CNPJ válido no cadastro: não dá para consultar o SPC.")
        return spc_abrir(u, ("cliente", v["c"]), "".join(ch for ch in c["documento"] if ch.isdigit()), v)
    if funcao == "spc_concluir":
        return spc_concluir(v)
    raise AssertionError(funcao)


def spc_ultima(alvo):
    feitas = [x for x in SPC_CONSULTAS if x["cliente"] == alvo and x["status"] != "pendente"]
    return _spc_json(feitas[-1]) if feitas else None


def spc_abrir(u, alvo, doc, v):
    cache = [x for x in SPC_CONSULTAS if x["doc"] == doc and x["status"] == "ok" and x["origem"] == v["o"]]
    if cache:
        x = dict(cache[-1], consulta_id=len(SPC_CONSULTAS) + 1, origem="cache", resposta=None, cliente=alvo)
        SPC_CONSULTAS.append(x)
        return {"pronto": True, "resultado": _spc_json(cache[-1]) | {"consulta_id": x["consulta_id"],
                                                                     "reaproveitada": True}}
    if v["o"] == "spc" and sum(1 for x in SPC_CONSULTAS if x["origem"] == "spc") >= SPC_LIMITE:
        raise ErroCRM(f"Limite de {SPC_LIMITE} consultas SPC no mês atingido. Fale com o gestor.")
    x = {"consulta_id": len(SPC_CONSULTAS) + 1, "em": "2026-11-17T10:00:00", "origem": v["o"],
         "status": "pendente", "cliente": alvo, "doc": doc, "tipo": "CNPJ" if len(doc) == 14 else "CPF",
         "por": u["nome"], "custo": 0, "motivo": v["m"]}
    SPC_CONSULTAS.append(x)
    return {"pronto": False, "consulta_id": x["consulta_id"], "documento": doc, "tipo": "J" if len(doc) == 14 else "F"}


def spc_concluir(v):
    import json
    x = next((x for x in SPC_CONSULTAS if x["consulta_id"] == v["i"] and x["status"] == "pendente"), None)
    if not x:
        raise ErroCRM("Consulta não encontrada ou já concluída.")
    r = json.loads(v["r"])
    x.update(status="erro" if r.get("erro") else "ok", score=r.get("score"), telefone=r.get("telefone"),
             email=r.get("email"), erro=r.get("erro"), detalhes=r.get("detalhes"),
             resposta=r.get("resposta") if x["origem"] == "teste" else None, custo=v["v"])
    return _spc_json(x)


SENHA_ERROS: dict[str, int] = {}   # login -> senhas erradas seguidas (migração 030)


def senha_conferir(token, senha):
    u = bf._u(token)
    if senha == u["senha"]:
        SENHA_ERROS.pop(u["login"], None)
        return {"ok": True}
    n = SENHA_ERROS.get(u["login"], 0) + 1
    if n >= 5:
        SENHA_ERROS.pop(u["login"], None)
        for t in [t for t, x in bf.SESSOES.items() if x["login"] == u["login"]]:
            del bf.SESSOES[t]
        return {"ok": False, "saiu": True, "mensagem": "Senha errada 5 vezes: o acesso ficou bloqueado por 15 min."}
    SENHA_ERROS[u["login"]] = n
    return {"ok": False, "saiu": False, "mensagem": f"Senha incorreta. Restam {5 - n} tentativas."}


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if funcao == "senha_conferir":
        bf.CHAMADAS.append(funcao)
        return senha_conferir(token, v["s"])
    if funcao.startswith("spc_") and funcao != "spc_relatorio":
        bf.CHAMADAS.append(funcao)
        return _spc(funcao, token, v)
    if funcao == "carteira":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        return [dict(c) for c in CLIENTES.values()]
    if funcao == "cliente_abrir":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        return _ficha(v["c"])
    if funcao == "cliente_registrar_contato":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        HISTORICO.setdefault(v["c"], []).insert(0, {"id": 99, "em": date.today().isoformat() + "T12:00:00-03:00",
                                                     "autor": u["nome"], "canal": v["ca"], "resultado": v["r"],
                                                     "obs": v["o"], "campanha": None})
        if v["p"]:
            CLIENTES[v["c"]]["proximo_contato"] = v["p"].isoformat()
        return {"marcou_oportunidade": False}
    if funcao == "oportunidades":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        todas = list(OPORTUNIDADES.values())
        ind = ("plastico", "borracha", "alimenticio")
        cat, sit, busca, per = v["c"], v["s"], (v["b"] or "").lower(), v.get("p") or "todas"
        itens = [c for c in todas
                 if (cat == "todas" or (cat == "industrias" and c["categoria"] in ind) or c["categoria"] == cat)
                 and (sit == "todas" or (sit == "livres" and not c["contato_feito_por"])
                      or (sit == "minhas" and c["contato_feito_por"] == u["id"])
                      or (sit == "com_contato" and c["contato_feito_por"]))
                 and (per == "todas" or faixa_compra(c) == per)
                 and (not busca or busca in c["nome"].lower())]
        cont = {"todas": len(todas), "industrias": sum(c["categoria"] in ind for c in todas),
                "livres": sum(not c["contato_feito_por"] for c in todas),
                "com_contato": sum(bool(c["contato_feito_por"]) for c in todas),
                "minhas": sum(c["contato_feito_por"] == u["id"] for c in todas)}
        cont |= {k: sum(c["categoria"] == k for c in todas) for k in ind}
        cont |= {k: sum(faixa_compra(c) == k for c in todas) for k in ("ano1", "ano2", "ano3", "mais3")}
        return {"contagem": cont, "itens": [dict(c) for c in itens]}
    if funcao == "contatos_listar":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        return [dict(c) | {"ultimo_contato": {"em": c["contato_feito_em"], "canal": "Telefone",
                                              "resultado": "Interessado", "obs": None},
                           "orcamento": None}
                for c in OPORTUNIDADES.values() if c["contato_feito_por"] == u["id"]]
    if funcao in ("oportunidade_desmarcar", "cliente_atribuir"):
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        if u["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        c = OPORTUNIDADES[v["c"]]
        if funcao == "oportunidade_desmarcar":
            c["contato_feito_por"] = c["contato_feito_por_nome"] = c["contato_feito_em"] = None
        else:
            OPORTUNIDADES.pop(v["c"])
        return None
    if funcao == "ultimas_vendas":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        itens = [{k: c.get(k) for k in ("codigo", "nome", "documento", "vendedor", "oportunidade", "categoria",
                                        "cadastrado_em", "ultima_compra", "dias_sem_comprar", "valor_ultima_compra",
                                        "valor_12m", "compras_12m", "valor_24m", "status")} for c in CLIENTES.values()]
        f = v["f"]
        if f == "nunca":
            itens = [x for x in itens if not x["ultima_compra"]]
        elif f.isdigit():
            itens = [x for x in itens if (x["dias_sem_comprar"] or 0) > int(f)]
        cont = {"todos": len(CLIENTES), "60": 2, "90": 1, "180": 0, "365": 0, "nunca": 1, "novos": 0}
        if SEM_051[0]:   # banco sem a migração 051: a função não aceita "d" e não devolve o total
            if "d" in v:
                from kairos.banco import FaltaMigracao
                raise FaltaMigracao("O servidor ainda não foi atualizado para esta versão. Fale com o administrador.")
            return {"contagem": cont, "itens": itens[:v["l"]]}
        ULTIMAS_PEDIDOS.append((v["l"], v["d"]))
        return {"contagem": cont, "total": len(itens), "itens": itens[v["d"]:v["d"] + v["l"]]}
    if funcao == "relatorio_vendas":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        g = v["g"] if not (v["g"] == "vendedor" and u["perfil"] != "gestor") else "cliente"
        linhas = {
            "cliente": [{"chave": "679547", "nome": "=HYPERLINK(\"http://mal\")", "cliente_codigo": 679547, "docs": 3,
                         "clientes": 1, "ultima": "2026-10-20", "valor": 41250.0},
                        {"chave": "555937", "nome": "BRISA FORTE COMPRESSORES LTDA", "cliente_codigo": 555937,
                         "docs": 2, "clientes": 1, "ultima": "2026-09-02", "valor": 13500.0}],
            "produto": [{"chave": "RC-1260", "nome": "Resistência cartucho", "docs": 4, "clientes": 2,
                         "quantidade": 60, "valor": 7200.0}],
            "mes": [{"chave": "2026-10", "nome": "2026-10", "docs": 5, "clientes": 2, "valor": 54750.0}],
        }.get(g, [{"chave": "x", "nome": "BEATRIZ MOURA", "docs": 5, "clientes": 2, "valor": 54750.0}])
        if g == "notas":
            linhas = [{"chave": 90, "nome": "BRISA FORTE", "numero": "NF-4471", "emitido_em": "2026-09-02",
                       "vendedor": "BEATRIZ MOURA", "cliente_codigo": 555937, "docs": 1, "valor": 4380.0}]
        return {"linhas": linhas, "total_valor": 54750.0, "total_docs": 5, "total_clientes": 2, "agrupar": g}
    if funcao == "cliente_usar_receita":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        c = CLIENTES[v["c"]]
        if v["e"] and c["email_receita"]:
            c["email"], c["email_receita"] = c["email_receita"], None
        if v["t"] and c["telefone_receita"]:
            c["telefone"], c["telefone_receita"] = c["telefone_receita"], None
        return None
    if funcao.startswith(("lead", "integracao_")) or funcao == "cliente_indicacoes":
        # servidor sem as migrações 021-023 (o banco_falso_leads cobre os leads do OpenBot)
        raise ErroCRM("O servidor ainda não foi atualizado para esta versão. Fale com o administrador.")
    return bf.chamar(funcao, token, **p)


def instalar():
    import kairos.rotas.clientes as cl
    import kairos.rotas.oportunidades as op
    import kairos.rotas.painel as pn
    import kairos.rotas.sessao as ss
    import kairos.rotas.spc as sp
    import kairos.rotas.vendas as vd
    ss.chamar = pn.chamar = cl.chamar = op.chamar = vd.chamar = sp.chamar = chamar
