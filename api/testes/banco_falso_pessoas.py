"""Contatos (pessoas) e anexos das fichas no banco simulado (mesmo contrato da migração 034)."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

import banco_falso as bf
import banco_falso_clientes as bc
from kairos.banco import ErroCRM

PESSOAS: dict[int, dict] = {}
ANEXOS: dict[int, dict] = {}
CONTEUDO: dict[int, bytes] = {}
LIMITE_TOTAL = {"bytes": 800 * 1048576}
_seq = {"p": 0, "a": 0}


def _agora():
    return datetime.now(timezone(timedelta(hours=-3))).isoformat(timespec="seconds")


def _dig(t):
    return re.sub(r"\D", "", t or "")


def _alvo(tipo, ident):
    if tipo == "cliente":
        if ident not in (bc.CLIENTES | bc.OPORTUNIDADES):
            raise ErroCRM("Cliente não encontrado ou fora da sua carteira.")
    elif tipo == "lead":
        import banco_falso_leads as bl
        if ident not in bl.LEADS:
            raise ErroCRM("Lead não encontrado.")
    else:
        raise ErroCRM("Ficha inválida.")


def _nome(uid):
    return next((u["nome"] for u in bf.USUARIOS.values() if u["id"] == uid), None)


def _pj(p, u):
    return {k: p[k] for k in ("id", "nome", "cargo", "telefone", "whatsapp", "email", "obs", "principal", "criado_em")} | {
        "criado_por": _nome(p["criado_por"]), "pode_excluir": u["perfil"] == "gestor" or p["criado_por"] == u["id"]}


def _aj(a, u):
    return {k: a[k] for k in ("id", "nome", "tipo", "tamanho", "descricao", "enviado_em")} | {
        "enviado_por": _nome(a["enviado_por"]), "pode_excluir": u["perfil"] == "gestor" or a["enviado_por"] == u["id"]}


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if funcao not in ("contatos_pessoas_listar", "contato_pessoa_salvar", "contato_pessoa_excluir", "anexos_listar",
                      "anexo_salvar", "anexo_abrir", "anexo_dados", "anexo_excluir", "anexos_espaco"):
        return PROXIMO[0](funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    u = bf._u(token)
    gestor = u["perfil"] == "gestor"
    if funcao == "contatos_pessoas_listar":
        _alvo(v["t"], v["i"])
        lst = [x for x in PESSOAS.values() if x["alvo"] == (v["t"], v["i"])]
        return [_pj(x, u) for x in sorted(lst, key=lambda x: (not x["principal"], x["nome"]))]
    if funcao == "contato_pessoa_salvar":
        _alvo(v["t"], v["a"])
        d = json.loads(v["d"])
        nome, tel, email = (d.get("nome") or "").strip(), (d.get("telefone") or "").strip() or None, (d.get("email") or "").strip().lower() or None
        if not nome:
            raise ErroCRM("Informe o nome do contato.")
        if not tel and not email:
            raise ErroCRM("Informe o telefone ou o e-mail do contato.")
        if tel and not 8 <= len(_dig(tel)) <= 13:
            raise ErroCRM("Telefone inválido (com DDD).")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ErroCRM("E-mail inválido.")
        alvo = (v["t"], v["a"])
        if v["i"] is not None and (v["i"] not in PESSOAS or PESSOAS[v["i"]]["alvo"] != alvo):
            raise ErroCRM("Contato não encontrado.")
        for x in PESSOAS.values():
            if x["alvo"] == alvo and x["id"] != v["i"] and ((tel and _dig(x["telefone"]) == _dig(tel)) or (email and x["email"] == email)):
                raise ErroCRM(f"Já existe um contato com este telefone ou e-mail ({x['nome']}).")
        if d.get("principal"):
            for x in PESSOAS.values():
                if x["alvo"] == alvo:
                    x["principal"] = False
        if v["i"] is None:
            _seq["p"] += 1
            x = {"id": _seq["p"], "alvo": alvo, "criado_por": u["id"], "criado_em": _agora()}
        else:
            x = PESSOAS[v["i"]]
        x.update(nome=nome, cargo=d.get("cargo") or None, telefone=tel, whatsapp=bool(d.get("whatsapp")), email=email,
                 obs=d.get("obs") or None, principal=bool(d.get("principal")))
        PESSOAS[x["id"]] = x
        return _pj(x, u)
    if funcao == "contato_pessoa_excluir":
        x = PESSOAS.get(v["i"])
        if not x:
            raise ErroCRM("Contato não encontrado.")
        _alvo(*x["alvo"])
        if not (gestor or x["criado_por"] == u["id"]):
            raise ErroCRM("Só quem cadastrou ou o gestor pode excluir o contato.")
        del PESSOAS[x["id"]]
        return None
    if funcao == "anexos_listar":
        _alvo(v["t"], v["i"])
        return [_aj(a, u) for a in sorted(ANEXOS.values(), key=lambda a: a["id"], reverse=True) if a["alvo"] == (v["t"], v["i"])]
    if funcao == "anexo_salvar":
        _alvo(v["t"], v["a"])
        dados = bytes(v["b"])
        if not dados:
            raise ErroCRM("Arquivo vazio.")
        if len(dados) > 10485760:
            raise ErroCRM("Arquivo maior que 10 MB.")
        if sum(a["tamanho"] for a in ANEXOS.values()) + len(dados) > LIMITE_TOTAL["bytes"]:
            raise ErroCRM("O espaço para anexos acabou (800 MB). Fale com o administrador.")
        _seq["a"] += 1
        a = {"id": _seq["a"], "alvo": (v["t"], v["a"]), "nome": v["n"], "tipo": v["m"], "tamanho": len(dados),
             "descricao": v["d"], "enviado_por": u["id"], "enviado_em": _agora(), "sha256": hashlib.sha256(dados).hexdigest()}
        ANEXOS[a["id"]] = a
        CONTEUDO[a["id"]] = dados
        return _aj(a, u)
    if funcao in ("anexo_abrir", "anexo_dados", "anexo_excluir"):
        a = ANEXOS.get(v["i"])
        if not a:
            raise ErroCRM("Anexo não encontrado.")
        _alvo(*a["alvo"])
        if funcao == "anexo_abrir":
            return _aj(a, u) | {"sha256": a["sha256"]}
        if funcao == "anexo_dados":
            return CONTEUDO[a["id"]]
        if not (gestor or a["enviado_por"] == u["id"]):
            raise ErroCRM("Só quem enviou ou o gestor pode excluir o anexo.")
        del ANEXOS[a["id"]], CONTEUDO[a["id"]]
        return None
    if funcao == "anexos_espaco":
        return {"usado": sum(a["tamanho"] for a in ANEXOS.values()), "limite": LIMITE_TOTAL["bytes"]}
    raise AssertionError(funcao)


PROXIMO = [bf.chamar]


def instalar(proximo=None):
    from kairos.rotas import pessoas_anexos
    PROXIMO[0] = proximo or PROXIMO[0]
    pessoas_anexos.chamar = chamar
