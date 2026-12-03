"""Leads do OpenBot no banco simulado (migração 021), por cima de banco_falso_admin.

Repete em Python as regras de crm.leads_receber / _lead_cruzar / _lead_json / leads_listar e das chaves.
Os clientes "do ERP" daqui servem para conferir o cruzamento (CNPJ, telefone, nome + cidade).
"""
import hashlib
import json
import re
import secrets
import unicodedata
from datetime import date, datetime, timedelta, timezone

import banco_falso as bf
import banco_falso_admin as bad
from kairos.banco import ErroCRM, SemPermissao, SessaoExpirada

INATIVO_DIAS = 180
CHAVES: dict[int, dict] = {}
CONTATOS: dict[int, list] = {}   # lead -> histórico (mais recente primeiro)
LEADS: dict[int, dict] = {}
_SEQ = {"chave": 0, "lead": 0}
VENDEDOR_DO_USUARIO = {2: 3}   # beatriz -> vendedor 3 (BEATRIZ MOURA)
VENDEDORES = {3: "BEATRIZ MOURA", 4: "DIEGO PRADO"}


def cnpj_com_dv(base12: str) -> str:
    """Completa os 2 dígitos verificadores (para montar CNPJs válidos nos testes)."""
    d = [int(x) for x in base12]
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        r = sum(a * b for a, b in zip(d, pesos)) % 11
        d.append(0 if r < 2 else 11 - r)
    return "".join(map(str, d))


HOJE = date.today()
CNPJ_DURANO, CNPJ_HELIX, CNPJ_LIVRE = cnpj_com_dv("111222330001"), cnpj_com_dv("444555660001"), cnpj_com_dv("777888990001")
CNPJ_MONTE_ACO = cnpj_com_dv("123123120001")   # cliente sem vendedor (está nas Oportunidades do banco_falso_clientes)
CLIENTES = [   # o que interessa de crm.clientes
    {"codigo": 9001, "nome": "INDUSTRIAS DURANO S A", "documento": CNPJ_DURANO, "telefone": "(19) 4000-1016",
     "telefone_receita": None, "cidade_uf": "SANTA BARBARA D'OESTE/SP", "ultima_compra": HOJE - timedelta(days=20),
     "vendedor_id": 4},
    {"codigo": 9002, "nome": "HELIX MAQUINAS E EQUIPAMENTOS LTDA", "documento": CNPJ_HELIX, "telefone": None,
     "telefone_receita": None, "cidade_uf": "CAMPINAS/SP", "ultima_compra": HOJE - timedelta(days=250),
     "vendedor_id": 3},
    {"codigo": 9003, "nome": "VITRUM EQUIPAMENTOS CIENTIFICOS LTDA", "documento": "00000000000100",
     "telefone": "(19) 4000-1009 / (19) 99021-1022", "telefone_receita": None, "cidade_uf": None,
     "ultima_compra": HOJE - timedelta(days=400), "vendedor_id": None},
    {"codigo": 9004, "nome": "LUMIAR EQUIPAMENTOS PARA LABORATORIOS LTDA", "documento": None, "telefone": None,
     "telefone_receita": None, "cidade_uf": "PIRACICABA/SP", "ultima_compra": HOJE - timedelta(days=30),
     "vendedor_id": None},
    {"codigo": 9005, "nome": "LUMIAR TRANSPORTES LTDA", "documento": None, "telefone": None,
     "telefone_receita": None, "cidade_uf": "CAMPINAS/SP", "ultima_compra": HOJE - timedelta(days=5),
     "vendedor_id": 4},
    {"codigo": 700103, "nome": "METALURGICA MONTE ACO LTDA", "documento": CNPJ_MONTE_ACO, "telefone": None,
     "telefone_receita": None, "cidade_uf": "SÃO PAULO/SP", "ultima_compra": HOJE - timedelta(days=68), "vendedor_id": None},
    {"codigo": 9006, "nome": "SELAMAX IND COM LTDA", "documento": None, "telefone": "4000-1010",
     "telefone_receita": None, "cidade_uf": "PIRACICABA/SP", "ultima_compra": None, "vendedor_id": None},
]


# ---------------------------------------------------------------- normalização (igual às funções do banco)
def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def lead_norm(p: str | None) -> str | None:
    s = re.sub(r"[^a-z0-9]+", " ", _sem_acento((p or "").lower()))
    s = re.sub(r" (ltda|s a|sa|me|epp|eireli|cia)(?= )", " ", f" {s} ")
    return s.strip() or None


def digitos(p: str | None) -> str:
    return re.sub(r"\D", "", p or "")


def lead_fone(p: str | None) -> str | None:
    x = digitos(p)
    if len(x) in (12, 13) and x.startswith("55"):
        x = x[2:]
    elif len(x) in (11, 12) and x.startswith("0"):
        x = x[1:]
    return x if len(x) in (10, 11) and not x.startswith("0") else None


def cnpj_valido(p: str | None) -> bool:
    return bool(p) and re.fullmatch(r"\d{14}", p) is not None and p != p[0] * 14 and cnpj_com_dv(p[:12]) == p


def _fone_casa(fone: str, campo: str | None, cidade_ok: bool) -> bool:
    if not fone or not campo:
        return False
    for parte in re.split(r"[/;,|]|\s{2,}| e | ou ", campo):
        d = digitos(parte)
        if lead_fone(parte) == fone or (cidade_ok and len(d) in (8, 9) and fone.endswith(d)):
            return True
    return fone in digitos(campo)


def _cidade(c: dict) -> str | None:
    return lead_norm((c["cidade_uf"] or "").split("/")[0]) if c["cidade_uf"] else None


def _mais_recente(lista):
    return sorted(lista, key=lambda c: c["ultima_compra"] or date.min, reverse=True)


def categoria_cnae(cnae: str | None) -> str | None:
    """Igual a crm._categoria_cnae."""
    d = digitos(cnae)
    if not d:
        return None
    if d.startswith(("222", "2031")):
        return "plastico"
    if d.startswith(("221", "2033")):
        return "borracha"
    if d.startswith(("10", "11")):
        return "alimenticio"
    return "geral"


def receita_gravar(lead: dict, dados: dict):
    """Igual a crm._lead_receita_gravar."""
    agora = datetime.now(timezone.utc).isoformat()
    if "erro" in dados:
        lead.update(receita_em=agora, receita_status=f"Receita: {dados['erro']}"[:200])
        return
    tel = (dados.get("telefone") or "").strip() or None
    if tel and lead_fone(tel) in lead["telefones"]:
        tel = None
    lead.update(situacao_receita=dados.get("situacao"), cnae=dados.get("cnae"), cnae_codigo=dados.get("cnae_codigo"),
                cidade_uf_receita=dados.get("cidade_uf"), nome_fantasia=(dados.get("nome_fantasia") or "").strip() or None,
                responsavel=dados.get("responsavel") or None, socios=dados.get("socios") or [], telefone_receita=tel,
                email_receita=(dados.get("email") or "").strip().lower() or None,
                categoria_auto=categoria_cnae(dados.get("cnae_codigo")), receita_em=agora,
                receita_status=f"Receita consultada em {date.today():%d/%m/%Y}")


def cruzar(lead: dict):
    achou, tipo = None, None
    if lead["cnpj"]:
        m = _mais_recente([c for c in CLIENTES if digitos(c["documento"]) == lead["cnpj"]])
        if m:
            achou, tipo = m[0], "cnpj"
    if not tipo and lead["telefones"]:
        m = _mais_recente([c for c in CLIENTES for f in lead["telefones"]
                           if _fone_casa(f, c["telefone"], lead["cidade_norm"] is not None and _cidade(c) == lead["cidade_norm"])
                           or _fone_casa(f, c["telefone_receita"], False)])
        if m:
            achou, tipo = m[0], "telefone"
    if not tipo and len(lead["nome_norm"]) >= 4:
        com_nome = [c for c in CLIENTES if f" {lead['nome_norm']} " in f" {lead_norm(c['nome'])} "]
        m = _mais_recente([c for c in com_nome if lead["cidade_norm"] and _cidade(c) == lead["cidade_norm"]])
        if m:
            achou, tipo = m[0], "nome"
        elif len(com_nome) == 1 and com_nome[0]["cidade_uf"] is None:
            achou, tipo = com_nome[0], "nome"
    lead["cliente_codigo"] = achou["codigo"] if tipo else None
    lead["correspondencia"] = tipo


def lead_json(lead: dict) -> dict:
    c = next((x for x in CLIENTES if x["codigo"] == lead["cliente_codigo"]), None)
    cli = None
    if c is None:
        sit, rotulo = "novo", "Novo: sem cadastro no ERP"
    else:
        uc = c["ultima_compra"]
        dias = (HOJE - uc).days if uc else None
        ativo = dias is not None and dias <= INATIVO_DIAS
        txt = ("cadastrado, nunca comprou" if uc is None
               else f"comprou há {dias} dias ({uc:%d/%m/%Y})" if ativo
               else f"sem comprar há {dias} dias (última compra em {uc:%d/%m/%Y})")
        if lead["correspondencia"] == "cnpj":
            sit = "cliente_ativo" if ativo else "cliente_inativo"
            rotulo = ("Cliente ativo: " if ativo else "Cliente inativo: ") + txt
        else:
            sit = "provavel_cliente"
            como = "telefone" if lead["correspondencia"] == "telefone" else "nome e cidade"
            rotulo = f"Provável cliente (mesmo {como} que {c['nome']}): {txt}"
        vend = VENDEDORES.get(c["vendedor_id"])
        cli = {"codigo": c["codigo"], "nome": c["nome"], "documento": c["documento"], "cidade_uf": c["cidade_uf"],
               "ultima_compra": uc.isoformat() if uc else None, "dias_sem_comprar": dias, "ativo": ativo,
               "vendedor_id": c["vendedor_id"] if vend else None, "vendedor": vend}
    campos = ("id", "origem", "rodada", "nome", "cnpj", "telefones", "cidade", "uf", "nota", "oferta", "observacao",
              "correspondencia", "contato_feito_por", "contato_feito_em", "vendedor_id", "status", "proximo_contato",
              "descartado_em", "descarte_motivo", "recebimentos", "recebido_em", "atualizado_em")
    ult = CONTATOS.get(lead["id"], [])
    quem = next((u["nome"] for u in bf.USUARIOS.values() if u["id"] == lead["contato_feito_por"]), None)
    g = lead.get
    receita = None if not g("receita_em") else {
        "situacao": g("situacao_receita"), "cnae": g("cnae"), "cnae_codigo": g("cnae_codigo"),
        "cidade_uf": g("cidade_uf_receita"), "nome_fantasia": g("nome_fantasia"), "responsavel": g("responsavel"),
        "socios": g("socios") or [], "telefone": g("telefone_receita"), "email": g("email_receita"),
        "consultado_em": g("receita_em"), "status": g("receita_status")}
    return {k: lead[k] for k in campos} | {
        "categoria": lead.get("categoria_manual") or lead.get("categoria_auto") or "geral",
        "categoria_auto": lead.get("categoria_auto"), "categoria_manual": lead.get("categoria_manual"), "receita": receita,
        "situacao": sit, "rotulo": rotulo, "cliente": cli, "contato_feito_por_nome": quem,
        "vendedor": VENDEDORES.get(lead["vendedor_id"]),
        "ultimo_contato": {x: ult[0][x] for x in ("em", "autor", "canal", "resultado")} if ult else None}


def acesso(u: dict, lead: dict) -> dict:
    c = next((x for x in CLIENTES if x["codigo"] == lead["cliente_codigo"]), None)
    cart = c["vendedor_id"] if c and c["vendedor_id"] in VENDEDORES else None
    vend = VENDEDOR_DO_USUARIO.get(u["id"])
    if lead["descartado_em"]:
        return {"pode": False, "marca": False, "motivo": "Lead descartado.", "dono": None}
    if u["perfil"] == "gestor":
        return {"pode": True, "marca": False, "motivo": None, "dono": None}
    if lead["vendedor_id"]:
        dono = VENDEDORES[lead["vendedor_id"]]
        return {"pode": lead["vendedor_id"] == vend, "marca": False, "dono": dono,
                "motivo": f"Este lead foi passado para {dono}."}
    if cart:
        dono = VENDEDORES[cart]
        return {"pode": cart == vend, "marca": False, "dono": dono,
                "motivo": f"Esta empresa já é cliente da carteira de {dono}."}
    if lead["contato_feito_por"]:
        dono = next(x["nome"] for x in bf.USUARIOS.values() if x["id"] == lead["contato_feito_por"])
        return {"pode": lead["contato_feito_por"] == u["id"], "marca": False, "dono": dono,
                "motivo": f"{dono} já fez contato com este lead."}
    return {"pode": True, "marca": True, "motivo": None, "dono": None}


# ---------------------------------------------------------------- chaves
def _chave(chave: str | None, escopo: str | None = "leads") -> dict:
    h = hashlib.sha256((chave or "").encode()).hexdigest()
    k = next((k for k in CHAVES.values() if k["hash"] == h and k["revogada_em"] is None), None)
    if not k:
        raise SessaoExpirada("Chave de acesso inválida ou cancelada.")
    if escopo and escopo not in k["escopos"]:
        o_que = {"consulta": "consultar os leads", "whatsapp": "trocar contatos com o WhatsApp (kairos AWH)"}.get(
            escopo, "enviar leads")
        raise SemPermissao(f"Esta chave não tem permissão para {o_que}. O administrador libera em Usuários e "
                           "acessos > Integrações.")
    k["usos"] += 1
    k["ultimo_uso"] = datetime.now(timezone.utc).isoformat()
    return k


def _escopos(lista) -> list[str]:
    v = sorted(set(lista or []))
    if not v:
        raise ErroCRM("Escolha pelo menos uma permissão para a chave.")
    if not set(v) <= {"leads", "consulta", "whatsapp"}:
        raise ErroCRM("Permissão inválida.")
    return v


SITUACOES_CONSULTA = ("todas", "novo", "cliente_ativo", "cliente_inativo", "provavel_cliente", "descartados", "tudo")


def consultar(chave: str, f: dict) -> dict:
    """crm.leads_consultar: leads da aba e o andamento, sem nada da carteira além da situação e do vendedor."""
    _chave(chave, "consulta")
    sit = f.get("situacao") or "todas"
    if sit not in SITUACOES_CONSULTA:
        raise ErroCRM("Situação inválida.")
    b = lead_norm(f.get("busca")) if f.get("busca") else None
    fone = digitos(f.get("busca")) if f.get("busca") and len(digitos(f["busca"])) >= 4 else None
    cnpj = digitos(f.get("cnpj")) or None
    desde = datetime.fromisoformat(f["desde"]) if f.get("desde") else None
    limite, pagina = min(max(int(f.get("limite") or 100), 1), 500), max(int(f.get("pagina") or 1), 1)
    achados = []
    for lead in LEADS.values():
        if sit != "tudo" and bool(lead["descartado_em"]) != (sit == "descartados"):
            continue
        if any((f.get("status") and lead["status"] != f["status"],
                f.get("origem") and lead["origem"].lower() != f["origem"].strip().lower(),
                f.get("rodada") and lead["rodada"] != f["rodada"], cnpj and lead["cnpj"] != cnpj,
                desde and datetime.fromisoformat(lead["atualizado_em"]) < desde)):
            continue
        if b and b not in f" {lead['nome_norm']} {lead['cidade_norm'] or ''} " and not (
                fone and (fone in (lead["cnpj"] or "") or fone in " ".join(lead["telefones"]))):
            continue
        j = lead_json(lead)
        if sit in ("todas", "descartados", "tudo") or j["situacao"] == sit:
            achados.append((lead, j))
    achados.sort(key=lambda x: (x[0]["atualizado_em"], x[0]["id"]), reverse=True)
    pag = achados[(pagina - 1) * limite:pagina * limite]
    campos = ("id", "origem", "rodada", "nome", "cnpj", "telefones", "cidade", "uf", "nota", "oferta", "observacao",
              "categoria", "situacao", "rotulo", "status", "proximo_contato", "contato_feito_em", "descartado_em",
              "descarte_motivo", "receita", "recebimentos", "recebido_em", "atualizado_em")
    itens = [{c: j[c] for c in campos} | {
        "vendedor": j["vendedor"] or (j["cliente"] or {}).get("vendedor"),
        "contato_feito_por": j["contato_feito_por_nome"], "descartado": bool(lead["descartado_em"]),
        "contatos": [{x: c[x] for x in ("em", "autor", "canal", "resultado", "obs")} for c in CONTATOS.get(lead["id"], [])],
    } for lead, j in pag]
    return {"total": len(achados), "pagina": pagina, "limite": limite, "tem_mais": pagina * limite < len(achados),
            "itens": itens, "consultado_em": datetime.now(timezone.utc).isoformat()}


def _admin(token):
    u = bf._u(token)
    if u["perfil"] != "gestor" or "usuarios" not in u["telas"]:
        raise ErroCRM("Seu acesso não inclui esta tela. Fale com o administrador.")
    return u


def _limpo(v, n):
    v = (v or "").strip() if isinstance(v, str) else None
    return v[:n] if v else None


def receber(chave: str, dados: dict) -> dict:
    k = _chave(chave)
    return gravar(k["nome"], k["id"], None, dados)


def gravar(origem: str, chave_id, criado_por, dados: dict) -> dict:
    leads = dados.get("leads")
    if not isinstance(leads, list) or not leads:
        raise ErroCRM('Envie a lista "leads" com pelo menos um lead.')
    if len(leads) > 100:
        raise ErroCRM("No máximo 100 leads por envio.")
    rodada = _limpo(dados.get("rodada"), 80)
    saida, erros, criados, atualizados = [], [], 0, 0
    agora = datetime.now(timezone.utc).isoformat()
    for i, it in enumerate(leads):
        avisos = []
        if not isinstance(it, dict):
            erros.append({"indice": i, "erro": "O lead precisa ser um objeto."})
            continue
        nome = re.sub(r"\s+", " ", it.get("nome") or "").strip()
        norm = lead_norm(nome)
        if not 2 <= len(nome) <= 150 or not norm:
            erros.append({"indice": i, "erro": "Informe o nome da empresa (2 a 150 letras)."})
            continue
        cnpj = digitos(it.get("cnpj")) or None
        if cnpj and not cnpj_valido(cnpj):
            avisos.append(f"CNPJ {it.get('cnpj')} inválido: ignorado.")
            cnpj = None
        brutos = it.get("telefones") if isinstance(it.get("telefones"), list) else []
        fones = list(dict.fromkeys(f for f in map(lead_fone, brutos) if f))
        if any(lead_fone(f) is None for f in brutos):
            avisos.append("Telefone sem DDD ou inválido: ignorado.")
        fones = fones[:5]
        cidade = _limpo(it.get("cidade"), 80)
        cid_norm = lead_norm(cidade)
        uf = (it.get("uf") or "").strip().upper() or None
        if uf and not re.fullmatch(r"[A-Z]{2}", uf):
            avisos.append("UF inválida: ignorada.")
            uf = None
        nota = it.get("nota") if isinstance(it.get("nota"), (int, float)) and 1 <= it["nota"] <= 5 else None
        nota = round(nota) if nota is not None else None
        oferta, obs = _limpo(it.get("oferta"), 500), _limpo(it.get("observacao"), 2000)

        lead = next((x for x in LEADS.values() if cnpj and x["cnpj"] == cnpj), None)
        if lead is None:
            lead = next((x for x in sorted(LEADS.values(), key=lambda y: y["id"])
                         if x["nome_norm"] == norm and x["cidade_norm"] == cid_norm and (x["cnpj"] is None or cnpj is None)),
                        None)
        if lead is None:
            _SEQ["lead"] += 1
            lead = {"id": _SEQ["lead"], "origem": origem, "chave_id": chave_id, "criado_por": criado_por,
                    "rodada": rodada, "nome": nome,
                    "nome_norm": norm, "cnpj": cnpj, "telefones": fones, "cidade": cidade, "cidade_norm": cid_norm,
                    "uf": uf, "nota": nota, "oferta": oferta, "observacao": obs, "cliente_codigo": None,
                    "correspondencia": None, "contato_feito_por": None, "contato_feito_em": None, "vendedor_id": None,
                    "descartado_em": None, "descarte_motivo": None, "status": "Novo", "proximo_contato": None,
                    "receita_em": None, "categoria_auto": None, "categoria_manual": None,
                    "recebimentos": 1, "recebido_em": agora, "atualizado_em": agora}
            LEADS[lead["id"]] = lead
            acao = "criado"
            criados += 1
        else:
            lead.update(rodada=rodada or lead["rodada"], nome=nome, nome_norm=norm, cnpj=cnpj or lead["cnpj"],
                        telefones=list(dict.fromkeys(lead["telefones"] + fones))[:5], cidade=cidade or lead["cidade"],
                        cidade_norm=cid_norm or lead["cidade_norm"], uf=uf or lead["uf"],
                        nota=nota if nota is not None else lead["nota"], oferta=oferta or lead["oferta"],
                        observacao=obs or lead["observacao"], recebimentos=lead["recebimentos"] + 1,
                        atualizado_em=agora)
            acao = "atualizado"
            atualizados += 1
        cruzar(lead)
        saida.append(lead_json(lead) | {"indice": i, "acao": acao, "avisos": avisos})
    return {"recebidos": len(leads), "criados": criados, "atualizados": atualizados, "erros": erros, "leads": saida}


def _visivel(u: dict) -> bool:
    return "oportunidades" in u["telas"]


def listar(token, situacao: str, busca: str | None) -> dict:
    u = bf._u(token)
    if not _visivel(u):
        raise ErroCRM("Seu acesso não inclui esta tela. Fale com o administrador.")
    gestor = u["perfil"] == "gestor"
    if situacao not in ("todas", "novo", "cliente_ativo", "cliente_inativo", "provavel_cliente", "descartados") \
            or (situacao == "descartados" and not gestor):
        raise ErroCRM("Situação inválida.")
    b = lead_norm(busca) if busca else None
    fone = digitos(busca) if busca and len(digitos(busca)) >= 4 else None
    todos = []
    for lead in LEADS.values():
        if bool(lead["descartado_em"]) != (situacao == "descartados"):
            continue
        a = acesso(u, lead)
        if not gestor and not a["pode"]:
            continue
        if b and b not in f" {lead['nome_norm']} {lead['cidade_norm'] or ''} " and not (
                fone and (fone in (lead["cnpj"] or "") or fone in " ".join(lead["telefones"]))):
            continue
        todos.append(lead_json(lead) | {"acesso": a})
    cont = {"todas": len(todos)} | {k: sum(1 for j in todos if j["situacao"] == k)
                                    for k in ("novo", "cliente_ativo", "cliente_inativo", "provavel_cliente")}
    itens = [j for j in todos if situacao in ("todas", "descartados") or j["situacao"] == situacao]
    itens.sort(key=lambda j: (j["recebido_em"], j["id"]), reverse=True)
    itens.sort(key=lambda j: -(j["nota"] or 0))   # nota maior primeiro; na mesma nota, o mais recente
    return {"itens": itens, "contagem": cont, "inativo_dias": INATIVO_DIAS}


def _lead(u: dict, lid) -> dict:
    if not _visivel(u):
        raise ErroCRM("Seu acesso não inclui esta tela. Fale com o administrador.")
    lead = LEADS.get(lid)
    if not lead or (u["perfil"] != "gestor" and not acesso(u, lead)["pode"]):
        raise ErroCRM("Lead não encontrado.")
    return lead


def _historico(lead, u, canal, resultado, obs):
    _SEQ["contato"] = _SEQ.get("contato", 0) + 1
    autor = "Gestor" if u["perfil"] == "gestor" else u["nome"]
    CONTATOS.setdefault(lead["id"], []).insert(0, {"id": _SEQ["contato"], "em": datetime.now(timezone.utc).isoformat(),
                                                  "autor": autor, "canal": canal, "resultado": resultado, "obs": obs})


def _gestor(token) -> dict:
    u = bf._u(token)
    if u["perfil"] != "gestor" or "oportunidades" not in u["telas"]:
        raise ErroCRM("Seu acesso não inclui esta tela. Fale com o administrador.")
    return u


STATUS = {"Pedido fechado": "Convertido", "Interessado": "Em negociação", "Contato errado": "Contato a revisar",
          "Sem interesse agora": "Sem interesse"}


def acoes(funcao, token, v):
    if funcao == "lead_abrir":
        u = bf._u(token)
        lead = _lead(u, v["i"])
        return lead_json(lead) | {"acesso": acesso(u, lead), "contatos": CONTATOS.get(lead["id"], [])}
    if funcao == "lead_registrar_contato":
        u = bf._u(token)
        lead = _lead(u, v["i"])
        a = acesso(u, lead)
        if not a["pode"]:
            raise ErroCRM(a["motivo"])
        if v["p"] and v["p"] < date.today():
            raise ErroCRM("A data do próximo contato já passou.")
        _historico(lead, u, v["c"], v["r"], (v["o"] or "").strip() or None)
        lead["status"] = STATUS.get(v["r"], "Em contato")
        lead["proximo_contato"] = v["p"].isoformat() if v["p"] else None
        if a["marca"]:
            lead["contato_feito_por"], lead["contato_feito_em"] = u["id"], datetime.now(timezone.utc).isoformat()
        return {"marcou": a["marca"]}
    g = _gestor(token)
    if funcao == "leads_importar":
        return gravar("Importação", None, g["id"], json.loads(v["d"]))
    lead = _lead(g, v["i"])
    if funcao == "lead_liberar":
        if lead["contato_feito_por"]:
            quem = next(x["nome"] for x in bf.USUARIOS.values() if x["id"] == lead["contato_feito_por"])
            lead["contato_feito_por"] = lead["contato_feito_em"] = None
            _historico(lead, g, "CRM", "Lead liberado", f"Marcação de contato de {quem} removida pelo gestor.")
        return None
    if funcao == "lead_passar":
        if lead["descartado_em"]:
            raise ErroCRM("Lead descartado: restaure antes.")
        if v["v"] is not None and v["v"] not in VENDEDORES:
            raise ErroCRM("Escolha um vendedor ativo.")
        lead.update(vendedor_id=v["v"], contato_feito_por=None, contato_feito_em=None)
        para = VENDEDORES.get(v["v"])
        _historico(lead, g, "CRM", "Lead passado" if para else "Lead devolvido",
                   f"Passado para {para}." if para else "Voltou a ficar livre para todos.")
        return None
    if funcao == "lead_descartar":
        if lead["descartado_em"]:
            raise ErroCRM("Este lead já foi descartado.")
        lead.update(descartado_em=datetime.now(timezone.utc).isoformat(), descarte_motivo=v["m"])
        _historico(lead, g, "CRM", "Lead descartado", v["m"])
        return None
    if funcao == "lead_restaurar":
        if lead["descartado_em"]:
            lead.update(descartado_em=None, descarte_motivo=None)
            _historico(lead, g, "CRM", "Lead restaurado", None)
        return None
    raise AssertionError(funcao)


# ---------------------------------------------------------------- kairos AWH (migração 050)
PESSOAS_WA = {   # pessoas de contato: as marcadas com WhatsApp entram no público das campanhas
    6: {"nome": "Bruna", "tipo": "cliente", "telefone": "(81) 99999-1111", "whatsapp": True, "empresa": "Ativa Ltda",
        "vendedor": "BEATRIZ MOURA", "status": "Novo", "situacao": "ativo", "sair_em": None},
    7: {"nome": "Caio", "tipo": "lead", "telefone": "+55 19 98888-2222", "whatsapp": True, "empresa": "Durano",
        "vendedor": None, "status": "Em contato", "situacao": None, "sair_em": None},
    8: {"nome": "Dora", "tipo": "cliente", "telefone": "(81) 3333-4444", "whatsapp": False, "empresa": "Ativa Ltda",
        "vendedor": "BEATRIZ MOURA", "status": "Novo", "situacao": "ativo", "sair_em": None},
    9: {"nome": "Edu", "tipo": "cliente", "telefone": "999", "whatsapp": True, "empresa": "Ativa Ltda",
        "vendedor": "BEATRIZ MOURA", "status": "Novo", "situacao": "inativo", "sair_em": None},
}
EVENTOS_WA: set = set()          # (chave, id do evento): reenviar não duplica
FICHA_WA: list[dict] = []        # o que foi para a ficha (crm.interacoes / crm.lead_contatos)


def whatsapp_contatos(chave: str, f: dict) -> dict:
    _chave(chave, "whatsapp")
    itens = []
    for pid, x in PESSOAS_WA.items():
        fone = lead_fone(x["telefone"])
        if not x["whatsapp"] or x["sair_em"] or not fone:
            continue
        if f.get("origem", "todos") != "todos" and x["tipo"] != f["origem"][:-1]:
            continue
        if f.get("situacao", "todas") != "todas" and x["situacao"] != f["situacao"][:-1]:
            continue
        itens.append({"ref": f"pessoa:{pid}", "nome": x["nome"], "cargo": None, "telefone": fone, "tipo": x["tipo"],
                      "empresa": x["empresa"], "cidade": None, "status": x["status"], "vendedor": x["vendedor"],
                      "situacao": x["situacao"]})
    lim, pag = f.get("limite", 2000), f.get("pagina", 1)
    return {"total": len(itens), "pagina": pag, "limite": lim, "tem_mais": pag * lim < len(itens),
            "itens": itens[(pag - 1) * lim: pag * lim],
            "opcoes": {"vendedores": sorted({x["vendedor"] for x in PESSOAS_WA.values() if x["vendedor"]}),
                       "status": sorted({x["status"] for x in PESSOAS_WA.values()})}}


def whatsapp_registrar(chave: str, d: dict) -> dict:
    k = _chave(chave, "whatsapp")
    r = {"registrados": 0, "repetidos": 0, "ignorados": []}
    for e in d["eventos"]:
        if (k["id"], e["id"]) in EVENTOS_WA:
            r["repetidos"] += 1
            continue
        EVENTOS_WA.add((k["id"], e["id"]))
        x = PESSOAS_WA.get(int(e["ref"].split(":")[1]))
        if not x:
            r["ignorados"].append({"id": e["id"], "motivo": "pessoa não encontrada"})
            continue
        sair = e["tipo"] == "descadastro"
        if sair:
            x["sair_em"] = e["em"] or datetime.now(timezone.utc).isoformat()   # sem data: agora
        FICHA_WA.append({"pessoa": x["nome"], "canal": "WhatsApp", "autor": k["nome"],
                         "resultado": "Pediu para não receber" if sair else "Mensagem enviada",
                         "obs": f'{x["nome"]} · Campanha "{e.get("campanha") or "sem nome"}" · pelo kairos AWH'})
        r["registrados"] += 1
    return r


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if funcao in ("spc_ultima_lead", "spc_consultar_lead"):   # consulta SPC na ficha do lead (migração 029)
        import banco_falso_clientes as bfc
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        if u["login"] not in bfc.PODE_SPC:
            raise ErroCRM("Você não tem autorização para consultar o SPC. Fale com o gestor.")
        lead = _lead(u, v["c"])
        if funcao == "spc_ultima_lead":
            return bfc.spc_ultima(("lead", lead["id"]))
        if not lead["cnpj"]:
            raise ErroCRM("O lead está sem CNPJ: não dá para consultar o SPC.")
        return bfc.spc_abrir(u, ("lead", lead["id"]), lead["cnpj"], v)
    if funcao == "leads_receita_pendentes":   # sem sessão (API em segundo plano / sincronização)
        bf.CHAMADAS.append(funcao)
        pend = sorted((x for x in LEADS.values() if x["cnpj"] and not x["descartado_em"] and not x["receita_em"]),
                      key=lambda x: x["id"])
        return [{"id": x["id"], "cnpj": x["cnpj"]} for x in pend[:v["l"]]]
    if funcao == "lead_receita_salvar":
        bf.CHAMADAS.append(funcao)
        receita_gravar(LEADS[v["i"]], json.loads(v["d"]))
        return None
    if funcao in ("lead_receita_atualizar", "lead_definir_categoria"):
        bf.CHAMADAS.append(funcao)
        lead = _lead(_gestor(token), v["i"])
        if funcao == "lead_definir_categoria":
            if v["c"] not in (None, "geral", "plastico", "borracha", "alimenticio"):
                raise ErroCRM("Ramo inválido.")
            lead["categoria_manual"] = v["c"]
            return None
        if not lead["cnpj"]:
            raise ErroCRM("Este lead não tem CNPJ.")
        receita_gravar(lead, json.loads(v["d"]))
        return None
    if funcao == "cliente_indicacoes":   # a rota só chama depois de cliente_abrir (que confere o acesso)
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        return [lead_json(x) for x in sorted(LEADS.values(), key=lambda y: y["recebido_em"], reverse=True)
                if x["cliente_codigo"] == v["c"] and x["correspondencia"] == "cnpj" and not x["descartado_em"]]
    if funcao in ("lead_abrir", "lead_registrar_contato", "leads_importar", "lead_liberar", "lead_passar",
                  "lead_descartar", "lead_restaurar"):
        bf.CHAMADAS.append(funcao)
        return acoes(funcao, token, v)
    if funcao not in ("integracao_conferir", "leads_receber", "leads_consultar", "leads_listar",
                      "integracao_chaves_listar", "integracao_chave_criar", "integracao_chave_escopos",
                      "integracao_chave_revogar", "whatsapp_contatos", "whatsapp_registrar"):
        return bad.chamar(funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    if funcao == "integracao_conferir":
        k = _chave(v["k"], None)
        return {"ok": True, "nome": k["nome"], "escopos": k["escopos"]}
    if funcao == "leads_receber":
        return receber(v["k"], json.loads(v["d"]))
    if funcao == "leads_consultar":
        return consultar(v["k"], json.loads(v["f"]))
    if funcao == "whatsapp_contatos":
        return whatsapp_contatos(v["k"], json.loads(v["f"]))
    if funcao == "whatsapp_registrar":
        return whatsapp_registrar(v["k"], json.loads(v["d"]))
    if funcao == "leads_listar":
        return listar(token, v["s"], v.get("b"))
    g = _admin(token)
    if funcao == "integracao_chaves_listar":
        return [{x: k[x] for x in ("id", "nome", "prefixo", "escopos", "criada_em", "ultimo_uso", "usos", "revogada_em")}
                | {"criada_por": g["nome"]} for k in sorted(CHAVES.values(), key=lambda k: k["id"], reverse=True)]
    if funcao == "integracao_chave_criar":
        nome = (v["n"] or "").strip()
        escopos = _escopos(v["e"])
        if not 2 <= len(nome) <= 60:
            raise ErroCRM("Dê um nome para a chave (ex.: OpenBot).")
        if sum(1 for k in CHAVES.values() if k["revogada_em"] is None) >= 10:
            raise ErroCRM("Já existem 10 chaves ativas. Cancele alguma antes de criar outra.")
        chave = "kai_" + secrets.token_hex(24)
        _SEQ["chave"] += 1
        CHAVES[_SEQ["chave"]] = {"id": _SEQ["chave"], "nome": nome, "prefixo": chave[:12], "escopos": escopos,
                                 "hash": hashlib.sha256(chave.encode()).hexdigest(),
                                 "criada_em": datetime.now(timezone.utc).isoformat(), "ultimo_uso": None, "usos": 0,
                                 "revogada_em": None}
        return {"id": _SEQ["chave"], "nome": nome, "prefixo": chave[:12], "chave": chave, "escopos": escopos}
    if funcao == "integracao_chave_escopos":
        escopos = _escopos(v["e"])
        k = CHAVES.get(v["i"])
        if not k or k["revogada_em"]:
            raise ErroCRM("Chave não encontrada ou já cancelada.")
        k["escopos"] = escopos
        return None
    if funcao == "integracao_chave_revogar":
        k = CHAVES.get(v["i"])
        if not k or k["revogada_em"]:
            raise ErroCRM("Chave não encontrada ou já cancelada.")
        k["revogada_em"] = datetime.now(timezone.utc).isoformat()
        return None
    raise AssertionError(funcao)


RODADA_01 = [   # "Qualificação — Rodada 01" do OpenBot (Durano e Helix com CNPJ, para ver o cruzamento)
    ("Helix", "Campinas", "Resistências de coleira (cinta) e controladores por zona", "(19) 4000-1019 / (19) 99019-1020", CNPJ_HELIX),
    ("Cerri Zanola", "Americana", "Resistências de coleira para cilindros e de cartucho para moldes", "(19) 4000-1017 / (19) 99017-1018", None),
    ("Extrusora Ribeira", "Ribeirão Preto", "Resistências de cartucho e coleira para extrusoras, com controladores", "(16) 4000-1006 / (16) 99007-1008", None),
    ("Ferronorte Máquinas", "Ribeirão Preto", "Resistências de coleira para extrusão, com controladores", "(16) 4000-1007 / (16) 99009-1010", None),
    ("Selamax", "Piracicaba", "Resistências para seladoras (cartucho e fita), com controladores", "(19) 4000-1010 / (19) 99011-1012", None),
    ("Termaq", "Ourinhos", "Resistências de cartucho para seladoras e datadores hot stamping", "(14) 4000-1005", None),
    ("Fornalha Equipamentos", "São Carlos", "Resistências para fornos e muflas (fio espiralado/kanthal)", "(16) 99005-1006", None),
    ("Lumiar", "Piracicaba", "Resistências aletadas/tubulares para estufas, com termostatos", "(19) 4000-1011", None),
    ("Vitrum", "Piracicaba", "Resistências tubulares e de imersão para estufas e banhos", "(19) 4000-1009", None),
    ("Durano", "Santa Bárbara d'Oeste", "Resistências de coleira para injetoras; compras via suprimentos", "(19) 4000-1016", CNPJ_DURANO),    ("Metalúrgica Monte Aço", "São Paulo", "Resistências tubulares para fornos de tratamento térmico", "(11) 4000-1001",
     CNPJ_MONTE_ACO),
]


RECEITA_EXEMPLO = {
    "situacao": "ATIVA", "cnae": "Fabricação de máquinas e equipamentos para as indústrias de alimentos",
    "cnae_codigo": "28.62-3-00", "cidade_uf": "CAMPINAS/SP", "nome_fantasia": None,
    "responsavel": "Sérgio Bastos", "socios": [{"nome": "Sérgio Bastos", "qualificacao": "Sócio-Administrador"}],
    "telefone": "(19) 4000-1018", "email": "compras@cliente.exemplo",
}


def receita_simulada(cnpj: str) -> dict:
    """OpenCNPJ de mentira (testes e demonstração): Helix com dados; o resto "não encontrado"."""
    return dict(RECEITA_EXEMPLO) if digitos(cnpj) == CNPJ_HELIX else {"erro": "CNPJ não encontrado na Receita"}


def semear():
    """Demonstração: chave do OpenBot e a Rodada 01 já recebida."""
    _SEQ["chave"] += 1
    CHAVES[_SEQ["chave"]] = {"id": _SEQ["chave"], "nome": "OpenBot", "prefixo": "kai_3f9a1c2e", "escopos": ["leads"],
                             "hash": "-", "criada_em": "2026-11-13T09:02:00-03:00", "ultimo_uso": "2026-11-13T09:15:00-03:00",
                             "usos": 1, "revogada_em": None}
    gravar("OpenBot", 1, None, {"rodada": "Rodada 01", "leads": [
        {"nome": n, "cidade": c, "uf": "SP", "nota": 5 if i < 6 else 4, "oferta": o, "cnpj": cnpj,
         "telefones": [t.strip() for t in f.split("/")]} for i, (n, c, o, f, cnpj) in enumerate(RODADA_01)]})
    for lead in LEADS.values():
        if lead["cnpj"]:
            receita_gravar(lead, receita_simulada(lead["cnpj"]))


def instalar(com_exemplos=False):
    """Liga o banco simulado (administração + leads) em todas as rotas."""
    r = bad.instalar(com_exemplos)
    from kairos import receita_leads
    receita_leads.receita.consultar = receita_simulada   # nunca sai para a internet no banco simulado
    receita_leads.chamar = chamar
    if com_exemplos:
        semear()
    from kairos.rotas import admin, atividades, campanhas, clientes, integracao, oportunidades, painel, sessao, spc, vendas
    for m in (admin, atividades, campanhas, clientes, integracao, oportunidades, painel, sessao, spc, vendas):
        m.chamar = chamar
    import banco_falso_fiscal   # módulo fiscal (migração 031)
    banco_falso_fiscal.instalar(chamar)
    import banco_falso_hoje   # Home: minhas tarefas; busca global (migração 032)
    banco_falso_hoje.instalar(chamar)
    import banco_falso_funil   # funil de vendas (migração 033)
    banco_falso_funil.instalar(chamar, com_exemplos)
    import banco_falso_pessoas   # contatos (pessoas) e anexos das fichas (migração 034)
    banco_falso_pessoas.instalar(chamar)
    import banco_falso_claude   # conector do Claude (migração 035)
    banco_falso_claude.instalar(chamar)
    import banco_falso_chat   # conversas: chat interno (migração 037)
    banco_falso_chat.instalar(chamar)
    return r
