"""Linha do tempo do cliente no banco simulado (mesmo contrato das funções da migração 015)."""
import json
from datetime import date, datetime, timedelta, timezone

import banco_falso as bf
import banco_falso_campanhas as bca
import banco_falso_clientes as bc
from kairos.banco import ErroCRM

ATIVIDADES: dict[int, dict] = {}
_seq = {"n": 0}


def _agora(horas=0):
    return (datetime.now(timezone(timedelta(hours=-3))) - timedelta(hours=horas)).isoformat(timespec="seconds")


def _nome(uid):
    return next((u["nome"] for u in bf.USUARIOS.values() if u["id"] == uid), None)


def _cliente(codigo):
    if codigo not in bc.CLIENTES and codigo not in bc.OPORTUNIDADES:
        raise ErroCRM("Cliente não encontrado ou fora da sua carteira.")


def _txt(d, campo, maximo, atual):
    if campo not in d:
        return atual
    v = (d[campo] or "").strip() or None
    if v and len(v) > maximo:
        raise ErroCRM(f'O campo "{campo}" passou do tamanho permitido.')
    return v


def _salvar(u, codigo, ident, d):
    _cliente(codigo)
    if ident is None:
        if d.get("tipo") not in ("comentario", "nota", "tarefa"):
            raise ErroCRM("Tipo de registro inválido.")
        _seq["n"] += 1
        a = {"id": _seq["n"], "alvo_tipo": "cliente", "alvo_id": codigo, "tipo": d["tipo"], "titulo": None, "texto": None,
             "dados": None, "prazo": None, "prioridade": None, "situacao": None, "responsavel_id": None,
             "usuario_id": u["id"], "autor": u["nome"], "em": _agora(), "editado_em": None}
        if a["tipo"] == "tarefa":
            a.update(situacao="A fazer", prioridade="Média", responsavel_id=u["id"])
    else:
        a = ATIVIDADES.get(ident)
        if not a or a["alvo_id"] != codigo:
            raise ErroCRM("Registro não encontrado.")
        if not (u["perfil"] == "gestor" or u["id"] in (a["usuario_id"], a["responsavel_id"])):
            raise ErroCRM("Só quem escreveu ou o gestor pode alterar.")
        a = dict(a) | {"editado_em": _agora()}
    a["titulo"] = _txt(d, "titulo", 200, a["titulo"])
    a["texto"] = _txt(d, "texto", 8000, a["texto"])
    if a["tipo"] == "comentario" and not a["texto"]:
        raise ErroCRM("Escreva o comentário.")
    if a["tipo"] in ("nota", "tarefa") and not a["titulo"]:
        raise ErroCRM("Informe o título.")
    if a["tipo"] == "tarefa":
        if "prazo" in d:
            a["prazo"] = d["prazo"] or None
        a["prioridade"] = _txt(d, "prioridade", 10, a["prioridade"]) or "Média"
        a["situacao"] = _txt(d, "situacao", 20, a["situacao"]) or "A fazer"
        if "responsavel_id" in d:
            r = d["responsavel_id"] or u["id"]
            if r != u["id"] and u["perfil"] != "gestor":
                raise ErroCRM("Só o gestor pode dar tarefa para outra pessoa.")
            if not _nome(r):
                raise ErroCRM("Responsável não encontrado.")
            a["responsavel_id"] = r
    ATIVIDADES[a["id"]] = a
    return a["id"]


def chamar(funcao, token=None, **p):
    v = [val for (_t, val) in p.values()]
    if funcao not in ("atividades_opcoes", "atividades_listar", "atividade_salvar", "atividade_excluir"):
        return bca.chamar(funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    u = bf._u(token)
    gestor = u["perfil"] == "gestor"
    if funcao == "atividades_opcoes":
        return {"eu": u["id"], "gestor": gestor,
                "usuarios": sorted(({"id": x["id"], "nome": x["nome"]} for x in bf.USUARIOS.values()
                                    if gestor or x["id"] == u["id"]), key=lambda x: x["nome"])}
    if funcao == "atividades_listar":
        _cliente(v[0])
        itens = [a | {"responsavel": _nome(a["responsavel_id"]),
                      "pode_editar": gestor or u["id"] in (a["usuario_id"], a["responsavel_id"]),
                      "pode_excluir": gestor or u["id"] == a["usuario_id"]}
                 for a in ATIVIDADES.values() if a["alvo_id"] == v[0]]
        return sorted(itens, key=lambda a: (a["em"], a["id"]), reverse=True)
    if funcao == "atividade_salvar":
        return _salvar(u, v[0], v[1], json.loads(v[2]))
    a = ATIVIDADES.get(v[0])
    if not a:
        raise ErroCRM("Registro não encontrado.")
    _cliente(a["alvo_id"])
    if not (gestor or a["usuario_id"] == u["id"]):
        raise ErroCRM("Só quem escreveu ou o gestor pode excluir.")
    del ATIVIDADES[v[0]]
    return None


def semear():
    """Alguns comentários, notas e tarefas para a ficha da Brisa Forte ficar cheia no modo demonstração."""
    if ATIVIDADES:
        return
    le = bf.USUARIOS["beatriz"]
    hoje = date.today()
    _salvar(le, 555937, None, {"tipo": "nota", "titulo": "Visita técnica",
                               "texto": "Extrusora de 90 mm, 6 zonas. Hoje usam coleira mica e trocam a cada 4 meses."})
    _salvar(le, 555937, None, {"tipo": "tarefa", "titulo": "Ligar para confirmar o orçamento ORC-5120",
                               "prazo": (hoje + timedelta(days=1)).isoformat(), "prioridade": "Alta"})
    _salvar(le, 555937, None, {"tipo": "comentario", "texto": "Pediu prazo de 15 dias para a entrega."})
    for i, a in enumerate(sorted(ATIVIDADES.values(), key=lambda x: x["id"])):
        a["em"] = _agora(horas=30 - i * 6)


def instalar(com_exemplos=False):
    """Liga o banco simulado (com a linha do tempo) em TODAS as rotas."""
    import kairos.rotas.atividades as at
    import kairos.rotas.campanhas as ca
    import kairos.rotas.clientes as cl
    import kairos.rotas.oportunidades as op
    import kairos.rotas.painel as pn
    import kairos.rotas.sessao as ss
    import kairos.rotas.vendas as vd
    for m in (at, ca, cl, op, pn, ss, vd):
        m.chamar = chamar
    if com_exemplos:
        semear()
