"""Home "Minhas tarefas" e busca global no banco simulado (mesmo contrato da migração 032)."""
import unicodedata
from datetime import date, timedelta

import banco_falso as bf
import banco_falso_atividades as ba
import banco_falso_clientes as bc

TELAS_CLIENTE = {"carteira", "oportunidades", "contatos", "campanhas", "ultimas", "dashboard"}
SEM_MIGRACAO = {"ligada": True}   # testes: False simula o servidor sem a migração 032


def _norm(t) -> str:
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def _dig(t) -> str:
    return "".join(ch for ch in str(t or "") if ch.isdigit())


def _meu(autor: str | None, u: dict) -> bool:
    """O último contato foi desta pessoa? (o banco simulado guarda só o nome; o real compara o id)"""
    primeiro = _norm(u["nome"]).split()[0]
    return bool(autor) and (_norm(autor).split() or [""])[0] in (primeiro, "gestor" if u["perfil"] == "gestor" else primeiro)


def minhas_tarefas(u: dict, dias: int) -> dict:
    hoje = date.today()
    ate = hoje + timedelta(days=dias)
    if not TELAS_CLIENTE & set(u["telas"]):
        return {"disponivel": False, "hoje": hoje.isoformat(), "tarefas": [], "retornos": []}
    todos = bc.CLIENTES | bc.OPORTUNIDADES
    tarefas = []
    for a in ba.ATIVIDADES.values():
        if a["tipo"] != "tarefa" or a["responsavel_id"] != u["id"] or a["situacao"] not in ("A fazer", "Em andamento"):
            continue
        prazo = date.fromisoformat(a["prazo"]) if a["prazo"] else None
        if prazo and prazo > ate:
            continue
        c = todos.get(a["alvo_id"])
        if not c:
            continue
        tarefas.append({"id": a["id"], "titulo": a["titulo"], "prazo": a["prazo"], "prioridade": a["prioridade"],
                        "situacao": a["situacao"], "cliente_codigo": c["codigo"], "cliente_nome": c["nome"],
                        "atrasada": bool(prazo and prazo < hoje), "hoje": prazo == hoje})
    tarefas.sort(key=lambda t: (t["prazo"] or "9999", {"Alta": 0, "Média": 1}.get(t["prioridade"], 2), t["id"]))
    retornos = []
    for c in todos.values():
        p = c.get("proximo_contato")
        hist = bc.HISTORICO.get(c["codigo"]) or []
        if p and date.fromisoformat(p) <= ate and hist and _meu(hist[0]["autor"], u):
            d = date.fromisoformat(p)
            retornos.append({"tipo": "cliente", "id": c["codigo"], "nome": c["nome"], "proximo": p, "atrasado": d < hoje,
                             "hoje": d == hoje, "ultimo_resultado": hist[0]["resultado"], "ultimo_canal": hist[0]["canal"]})
    try:
        import banco_falso_leads as bl
        if "oportunidades" in u["telas"]:
            for lead in bl.LEADS.values():
                p = lead.get("proximo_contato")
                hist = bl.CONTATOS.get(lead["id"]) or []
                if p and not lead.get("descartado_em") and date.fromisoformat(p) <= ate and hist and _meu(hist[0]["autor"], u):
                    d = date.fromisoformat(p)
                    retornos.append({"tipo": "lead", "id": lead["id"], "nome": lead["nome"], "proximo": p,
                                     "atrasado": d < hoje, "hoje": d == hoje, "ultimo_resultado": hist[0]["resultado"],
                                     "ultimo_canal": hist[0]["canal"]})
    except ImportError:
        pass
    retornos.sort(key=lambda r: (r["proximo"], r["nome"]))
    conta = lambda chave: sum(1 for t in tarefas if t[chave]) + sum(1 for r in retornos if r[chave.replace("atrasada", "atrasado")])  # noqa: E731
    return {"disponivel": True, "hoje": hoje.isoformat(), "ate": ate.isoformat(), "tarefas": tarefas, "retornos": retornos,
            "atrasados": conta("atrasada"), "de_hoje": conta("hoje")}


def busca_global(u: dict, texto: str, limite: int) -> dict:
    q, dig = _norm(texto.strip()), _dig(texto)
    if len(q) < 2 and len(dig) < 2:
        return {"clientes": [], "leads": []}
    clientes, leads = [], []
    if TELAS_CLIENTE & set(u["telas"]):
        visiveis = bc.CLIENTES | bc.OPORTUNIDADES
        for c in visiveis.values():
            alvo = _norm(" ".join(str(c.get(k) or "") for k in ("nome", "codigo", "documento", "responsavel", "cidade_uf",
                                                                 "email", "telefone")))
            if q in alvo or (len(dig) >= 3 and dig in _dig(c.get("documento")) + " " + _dig(c.get("telefone"))):
                ordem = 0 if str(c["codigo"]) == texto.strip() else 1 if _norm(c["nome"]).startswith(q) else 2
                clientes.append((ordem, c["nome"], {k: c.get(k) for k in ("codigo", "nome", "documento", "tipo_doc",
                                                                           "cidade_uf", "status", "telefone", "vendedor")}))
        clientes = [x[2] for x in sorted(clientes, key=lambda x: x[:2])[:limite]]
    if "oportunidades" in u["telas"]:
        try:
            import banco_falso_leads as bl
            for lead in bl.LEADS.values():
                alvo = _norm(" ".join(str(lead.get(k) or "") for k in ("nome", "cnpj", "cidade", "uf")))
                tels = " ".join(lead.get("telefones") or [])
                if not lead.get("descartado_em") and (q in alvo or (len(dig) >= 3 and dig in (lead.get("cnpj") or "") + " " + tels)):
                    leads.append((1 if _norm(lead["nome"]).startswith(q) else 2, lead["nome"],
                                  {k: lead.get(k) for k in ("id", "nome", "cnpj", "cidade", "uf", "status", "origem")}))
            leads = [x[2] for x in sorted(leads, key=lambda x: x[:2])[:limite]]
        except ImportError:
            leads = []
    return {"clientes": clientes, "leads": leads}


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if funcao not in ("minhas_tarefas", "busca_global"):
        return PROXIMO[0](funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    u = bf._u(token)
    if not SEM_MIGRACAO["ligada"]:
        from kairos.banco import ErroCRM
        raise ErroCRM("O servidor ainda não foi atualizado para esta versão. Fale com o administrador.")
    if funcao == "minhas_tarefas":
        return minhas_tarefas(u, v["d"])
    return busca_global(u, v["t"], v["l"])


PROXIMO = [bf.chamar]


def instalar(proximo=None):
    from kairos.rotas import hoje
    PROXIMO[0] = proximo or PROXIMO[0]
    hoje.chamar = chamar
