"""Funil de vendas no banco simulado (mesmo contrato da migração 033)."""
import json
from datetime import date, datetime, timedelta, timezone

import banco_falso as bf
import banco_falso_clientes as bc
from kairos.banco import ErroCRM

MOTIVOS = ["Preço", "Prazo de entrega", "Especificação técnica não atende", "Comprou do concorrente",
           "Sem retorno do cliente", "Projeto adiado ou cancelado", "Outro"]
ORIGENS = ["Cliente da carteira", "Prospecção", "Indicação", "Site", "OpenBot", "Feira / evento", "Campanha", "Outro"]
ETAPAS: list[dict] = []
NEGOCIOS: dict[int, dict] = {}
HIST: dict[int, list] = {}
_seq = {"etapa": 0, "neg": 0}


def _reiniciar():
    ETAPAS.clear(); NEGOCIOS.clear(); HIST.clear(); _seq.update(etapa=0, neg=0)
    for nome, ordem, prob, tipo in [("Prospecção", 1, 10, "aberta"), ("Contato feito", 2, 20, "aberta"),
                                    ("Especificação técnica", 3, 40, "aberta"), ("Orçamento", 4, 60, "aberta"),
                                    ("Negociação", 5, 80, "aberta"), ("Ganho", 90, 100, "ganho"), ("Perdido", 91, 0, "perdido")]:
        _seq["etapa"] += 1
        ETAPAS.append({"id": _seq["etapa"], "nome": nome, "ordem": ordem, "probabilidade": prob, "tipo": tipo, "ativa": True})


_reiniciar()


def _agora():
    return datetime.now(timezone(timedelta(hours=-3)))


def _u(token):
    u = bf._u(token)
    if "funil" not in u["telas"]:
        raise ErroCRM("Seu acesso não inclui o Funil de vendas. Fale com o administrador.")
    return u


def _etapa(eid):
    return next((e for e in ETAPAS if e["id"] == eid), None)


def _json(n):
    e = _etapa(n["etapa_id"])
    hoje = date.today()
    return {k: n[k] for k in ("id", "titulo", "situacao", "valor", "cliente_codigo", "lead_id", "alvo_nome", "etapa_id",
                              "previsao", "origem", "obs", "dono_id", "motivo_perda", "motivo_perda_obs", "fechado_em",
                              "orcamento_numero", "criado_em", "atualizado_em")} | {
        "alvo": "cliente" if n["cliente_codigo"] else "lead", "etapa": e["nome"], "etapa_tipo": e["tipo"],
        "probabilidade": n["probabilidade"] if n["probabilidade"] is not None else e["probabilidade"],
        "probabilidade_propria": n["probabilidade"] is not None,
        "dono": next((u["nome"] for u in bf.USUARIOS.values() if u["id"] == n["dono_id"]), None),
        "etapa_desde": n["etapa_desde"].isoformat(), "dias_parado": max(0, (hoje - n["etapa_desde"].date()).days),
        "previsao_vencida": n["situacao"] == "aberto" and bool(n["previsao"]) and n["previsao"] < hoje.isoformat()}


def _neg(u, nid):
    n = NEGOCIOS.get(nid)
    if not n or not (u["perfil"] == "gestor" or n["dono_id"] == u["id"]):
        raise ErroCRM("Negócio não encontrado.")
    return n


def _hist(nid, u, evento, detalhe=None):
    HIST.setdefault(nid, []).insert(0, {"em": _agora().isoformat(), "autor": u["nome"], "evento": evento, "detalhe": detalhe})


def _abertas():
    return sorted((e for e in ETAPAS if e["tipo"] == "aberta" and e["ativa"]), key=lambda e: e["ordem"])


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if not (funcao.startswith(("negocio", "funil_"))):
        return PROXIMO[0](funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    u = _u(token)
    gestor = u["perfil"] == "gestor"
    if funcao == "funil_opcoes":
        return {"eu": u["id"], "gestor": gestor,
                "etapas": [{k: e[k] for k in ("id", "nome", "ordem", "probabilidade", "tipo")}
                           for e in sorted((e for e in ETAPAS if e["ativa"]), key=lambda e: e["ordem"])],
                "motivos_perda": MOTIVOS, "origens": ORIGENS,
                "usuarios": sorted(({"id": x["id"], "nome": x["nome"]} for x in bf.USUARIOS.values()
                                    if x["login"] != "admin" and (gestor or x["id"] == u["id"])), key=lambda x: x["nome"])}
    if funcao == "negocios_listar":
        f = json.loads(v["f"])
        sit = f.get("situacao", "aberto")
        busca = (f.get("busca") or "").lower()
        out = [n for n in NEGOCIOS.values()
               if (gestor or n["dono_id"] == u["id"]) and (sit == "todos" or n["situacao"] == sit)
               and (not f.get("dono_id") or n["dono_id"] == f["dono_id"])
               and (not f.get("cliente_codigo") or n["cliente_codigo"] == f["cliente_codigo"])
               and (not f.get("lead_id") or n["lead_id"] == f["lead_id"])
               and (not f.get("origem") or n["origem"] == f["origem"])
               and (not busca or busca in f"{n['titulo']} {n['alvo_nome']}".lower())]
        return [_json(n) for n in sorted(out, key=lambda n: n["atualizado_em"], reverse=True)]
    if funcao == "negocio_abrir":
        return _json(_neg(u, v["i"])) | {"historico": HIST.get(v["i"], [])}
    if funcao == "negocio_salvar":
        d = json.loads(v["d"])
        if v["i"] is None:
            if d.get("cliente_codigo"):
                c = (bc.CLIENTES | bc.OPORTUNIDADES).get(d["cliente_codigo"])
                if not c:
                    raise ErroCRM("Cliente não encontrado ou fora da sua carteira.")
                alvo = {"cliente_codigo": c["codigo"], "lead_id": None, "alvo_nome": c["nome"]}
            else:
                import banco_falso_leads as bl
                lead = bl.LEADS.get(d.get("lead_id"))
                if not lead:
                    raise ErroCRM("Lead não encontrado.")
                alvo = {"cliente_codigo": None, "lead_id": lead["id"], "alvo_nome": lead["nome"]}
            ab = _abertas()
            e = next((x for x in ab if x["id"] == d.get("etapa_id")), None) if d.get("etapa_id") else ab[0]
            if not e:
                raise ErroCRM("Etapa inválida.")
            _seq["neg"] += 1
            agora = _agora()
            n = alvo | {"id": _seq["neg"], "titulo": None, "etapa_id": e["id"], "situacao": "aberto", "valor": 0,
                        "probabilidade": None, "previsao": None, "origem": None, "obs": None, "dono_id": u["id"],
                        "motivo_perda": None, "motivo_perda_obs": None, "fechado_em": None, "orcamento_numero": None,
                        "etapa_desde": agora, "criado_por": u["id"], "criado_em": agora.isoformat(),
                        "atualizado_em": agora.isoformat()}
            novo = True
        else:
            n = dict(_neg(u, v["i"]))
            novo = False
        if novo or "titulo" in d:
            if not (d.get("titulo") or "").strip():
                raise ErroCRM("Informe o título do negócio.")
            n["titulo"] = d["titulo"].strip()
        for k in ("valor", "previsao", "obs", "probabilidade"):
            if k in d:
                n[k] = float(d[k] or 0) if k == "valor" else d[k]   # o banco guarda NUMERIC e devolve número
        if "origem" in d:
            if d["origem"] and d["origem"] not in ORIGENS:
                raise ErroCRM("Origem inválida.")
            n["origem"] = d["origem"]
        if d.get("dono_id") and d["dono_id"] != n["dono_id"]:
            if not gestor:
                raise ErroCRM("Só o gestor passa o negócio para outra pessoa.")
            n["dono_id"] = d["dono_id"]
        n["atualizado_em"] = _agora().isoformat()
        NEGOCIOS[n["id"]] = n
        _hist(n["id"], u, "criado" if novo else "editado")
        return n["id"]
    if funcao == "negocio_mover":
        n = _neg(u, v["i"])
        if n["situacao"] != "aberto":
            raise ErroCRM("Negócio fechado: reabra antes de mudar de etapa.")
        e = next((x for x in _abertas() if x["id"] == v["e"]), None)
        if not e:
            raise ErroCRM("Etapa inválida. Para ganhar ou perder, use os botões do negócio.")
        if e["id"] != n["etapa_id"]:
            n.update(etapa_id=e["id"], etapa_desde=_agora(), atualizado_em=_agora().isoformat())
            _hist(n["id"], u, "etapa", e["nome"])
        return _json(n)
    if funcao == "negocio_fechar":
        n = _neg(u, v["i"])
        if n["situacao"] != "aberto":
            raise ErroCRM("Este negócio já está fechado.")
        if v["r"] == "perdido":
            if v["m"] not in MOTIVOS:
                raise ErroCRM("Escolha o motivo da perda.")
            if v["m"] == "Outro" and not (v["o"] or "").strip():
                raise ErroCRM("Explique o motivo da perda.")
        e = next(x for x in ETAPAS if x["tipo"] == v["r"])
        n.update(situacao=v["r"], etapa_id=e["id"], etapa_desde=_agora(), fechado_em=_agora().isoformat(),
                 motivo_perda=v["m"] if v["r"] == "perdido" else None,
                 motivo_perda_obs=(v["o"] or None) if v["r"] == "perdido" else None, atualizado_em=_agora().isoformat())
        _hist(n["id"], u, v["r"], v["m"])
        return _json(n)
    if funcao == "negocio_reabrir":
        n = _neg(u, v["i"])
        if n["situacao"] == "aberto":
            raise ErroCRM("Este negócio já está aberto.")
        ab = _abertas()
        e = next((x for x in ab if x["id"] == v["e"]), ab[-1])
        n.update(situacao="aberto", etapa_id=e["id"], etapa_desde=_agora(), fechado_em=None, motivo_perda=None,
                 motivo_perda_obs=None)
        _hist(n["id"], u, "reaberto", e["nome"])
        return _json(n)
    if funcao == "negocio_excluir":
        n = _neg(u, v["i"])
        if not (gestor or n["criado_por"] == u["id"]):
            raise ErroCRM("Só quem criou ou o gestor pode excluir. Se não vai acontecer, marque como perdido.")
        del NEGOCIOS[n["id"]]
        HIST.pop(n["id"], None)
        return None
    if funcao == "funil_etapas_salvar":
        if not gestor:
            raise ErroCRM("Só o gestor muda as etapas do funil.")
        lista = json.loads(v["d"])
        ids = []
        for i, x in enumerate(lista, start=1):
            if x.get("id"):
                e = _etapa(x["id"])
                if not e or e["tipo"] != "aberta":
                    raise ErroCRM("Etapa não encontrada.")
                e.update(nome=x["nome"], probabilidade=x["probabilidade"], ordem=i, ativa=True)
            else:
                _seq["etapa"] += 1
                e = {"id": _seq["etapa"], "nome": x["nome"], "ordem": i, "probabilidade": x["probabilidade"],
                     "tipo": "aberta", "ativa": True}
                ETAPAS.append(e)
            ids.append(e["id"])
        if any(n["situacao"] == "aberto" and n["etapa_id"] not in ids for n in NEGOCIOS.values()):
            raise ErroCRM("Há negócios abertos na etapa que saiu da lista. Mova-os antes de tirar a etapa.")
        for e in ETAPAS:
            if e["tipo"] == "aberta" and e["id"] not in ids:
                e["ativa"] = False
        return chamar("funil_opcoes", token)["etapas"]
    raise AssertionError(funcao)


def semear():
    """Alguns negócios para a demonstração."""
    if NEGOCIOS:
        return
    le = bf.USUARIOS["beatriz"]
    ab = _abertas()
    exemplos = [(555937, "Coleiras cerâmicas para extrusora 90 mm", 18500, 0, 12, "Cliente da carteira"),
                (679547, "Resistências tubulares - reposição anual", 42300, 3, 3, "Cliente da carteira"),
                (512300, "Cartuchos para seladora", 7800, 1, 20, "Indicação"),
                (625871, "Controlador + resistência para forno", 3200, 4, 1, "Prospecção"),
                (700101, "Painel de controle de temperatura", 26900, 2, 6, "Prospecção")]
    for cod, titulo, valor, etapa, dias, origem in exemplos:
        c = (bc.CLIENTES | bc.OPORTUNIDADES)[cod]
        _seq["neg"] += 1
        quando = _agora() - timedelta(days=dias)
        NEGOCIOS[_seq["neg"]] = {
            "id": _seq["neg"], "titulo": titulo, "cliente_codigo": cod, "lead_id": None, "alvo_nome": c["nome"],
            "etapa_id": ab[etapa]["id"], "situacao": "aberto", "valor": valor, "probabilidade": None,
            "previsao": (date.today() + timedelta(days=30 - dias)).isoformat(), "origem": origem, "obs": None,
            "dono_id": le["id"], "motivo_perda": None, "motivo_perda_obs": None, "fechado_em": None,
            "orcamento_numero": None, "etapa_desde": quando, "criado_por": le["id"],
            "criado_em": quando.isoformat(), "atualizado_em": quando.isoformat()}
        _hist(_seq["neg"], le, "criado", f"em {ab[etapa]['nome']}")


PROXIMO = [bf.chamar]


def instalar(proximo=None, com_exemplos=False):
    from kairos.rotas import funil
    PROXIMO[0] = proximo or PROXIMO[0]
    funil.chamar = chamar
    for x in bf.USUARIOS.values():   # o banco real dá a tela 'funil' a quem tem Carteira/Oportunidades
        if ("carteira" in x["telas"] or "oportunidades" in x["telas"]) and "funil" not in x["telas"]:
            x["telas"] = x["telas"] + ["funil"]
    if com_exemplos:
        semear()
