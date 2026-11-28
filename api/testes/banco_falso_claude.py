"""Conector do Claude no banco simulado (mesmo contrato da migração 035)."""
import json
import secrets
import time

import banco_falso as bf
from kairos.banco import ErroCRM, SessaoExpirada

CLIENTES: dict[str, dict] = {}
CODIGOS: dict[str, dict] = {}
CONEXOES: dict[int, dict] = {}
_seq = {"c": 0}


def _usuario_id(login):
    return bf.USUARIOS[login]["id"]


def _login(uid):
    return next(k for k, u in bf.USUARIOS.items() if u["id"] == uid)


def _valida(c):
    return c["revogada"] is None and bf.USUARIOS[_login(c["usuario_id"])].get("ativo", True)


def _json(c):
    return {"conexao_id": c["id"], "usuario_id": c["usuario_id"], "client_id": c["client_id"], "escopos": c["escopos"],
            "recurso": c["recurso"], "access_expira": int(c["access_expira"]), "refresh_expira": int(c["refresh_expira"])}


def _ts(v):
    return v.timestamp() if hasattr(v, "timestamp") else float(v)


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if not funcao.startswith("claude_"):
        return PROXIMO[0](funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    agora = time.time()
    if funcao == "claude_cliente_salvar":
        CLIENTES[v["i"]] = json.loads(v["d"])
        return None
    if funcao == "claude_cliente_obter":
        return CLIENTES.get(v["i"])
    if funcao == "claude_autorizar":
        u = bf._u(token)
        if v["k"] not in CLIENTES:
            raise ErroCRM("Programa não encontrado. Comece a conexão de novo pelo Claude.")
        CODIGOS[v["h"]] = {"client_id": v["k"], "usuario_id": u["id"], "dados": json.loads(v["d"]), "expira": agora + 300, "usado": False}
        return {"usuario": u["nome"]}
    if funcao == "claude_codigo_obter":
        k = CODIGOS.get(v["h"])
        if not k or k["usado"] or k["expira"] <= agora:
            return None
        return {"client_id": k["client_id"], "usuario_id": k["usuario_id"], "dados": k["dados"], "expira_em": int(k["expira"])}
    if funcao == "claude_codigo_trocar":
        k = CODIGOS.get(v["c"])
        if not k or k["usado"] or k["expira"] <= agora or k["client_id"] != v["k"]:
            raise ErroCRM("Código de autorização inválido ou já usado.")
        k["usado"] = True
        _seq["c"] += 1
        CONEXOES[_seq["c"]] = {"id": _seq["c"], "usuario_id": k["usuario_id"], "client_id": k["client_id"],
                               "cliente_nome": CLIENTES[k["client_id"]].get("client_name"), "access_hash": v["a"],
                               "access_expira": _ts(v["ae"]), "refresh_hash": v["r"], "refresh_expira": _ts(v["re"]),
                               "escopos": k["dados"].get("scopes") or [], "recurso": k["dados"].get("resource"),
                               "revogada": None, "sessao": None, "ultimo_uso": None}
        return _seq["c"]
    if funcao in ("claude_refresh_obter", "claude_access_obter"):
        campo = "refresh" if funcao == "claude_refresh_obter" else "access"
        c = next((c for c in CONEXOES.values() if c[f"{campo}_hash"] == v["h"]), None)
        if not c or c[f"{campo}_expira"] <= agora or not _valida(c):
            return None
        return _json(c)
    if funcao == "claude_refresh_trocar":
        c = next((c for c in CONEXOES.values() if c["refresh_hash"] == v["h"]), None)
        if not c or c["client_id"] != v["k"] or c["refresh_expira"] <= agora or not _valida(c):
            raise ErroCRM("Token de renovação inválido.")
        c.update(access_hash=v["a"], access_expira=_ts(v["ae"]), refresh_hash=v["r"], refresh_expira=_ts(v["re"]))
        return c["id"]
    if funcao == "claude_sessao":
        c = next((c for c in CONEXOES.values() if c["access_hash"] == v["h"]), None)
        if not c or c["access_expira"] <= agora or not _valida(c):
            raise SessaoExpirada("Conexão do Claude expirada ou desligada. Conecte de novo.")
        if c["sessao"]:
            bf.SESSOES.pop(c["sessao"], None)
        s = secrets.token_hex(32)
        bf.SESSOES[s] = {"login": _login(c["usuario_id"]), "pendente": False}
        c.update(sessao=s, ultimo_uso=agora)
        return s
    if funcao == "claude_token_revogar":
        for c in CONEXOES.values():
            if v["h"] in (c["access_hash"], c["refresh_hash"]) and c["revogada"] is None:
                c["revogada"] = agora
                bf.SESSOES.pop(c["sessao"] or "", None)
        return None
    if funcao == "claude_conexoes_listar":
        u = bf._u(token)
        return [{"id": c["id"], "programa": c["cliente_nome"] or "Claude", "criado_em": "2026-11-26T10:00:00-03:00",
                 "ultimo_uso": c["ultimo_uso"], "ativa": _valida(c)} for c in CONEXOES.values()
                if c["usuario_id"] == u["id"] and c["revogada"] is None]
    if funcao == "claude_conexao_revogar":
        u = bf._u(token)
        c = CONEXOES.get(v["i"])
        if not c or not (c["usuario_id"] == u["id"] or u["login"] == "admin"):
            raise ErroCRM("Conexão não encontrada.")
        c["revogada"] = agora
        bf.SESSOES.pop(c["sessao"] or "", None)
        return None
    raise AssertionError(funcao)


PROXIMO = [bf.chamar]


def _todas(funcao, token=None, **p):
    """As ferramentas do Claude usam funções de vários módulos do banco simulado (cada um ligado só na sua rota)."""
    import banco_falso_funil
    import banco_falso_hoje
    import banco_falso_pessoas
    if funcao in ("minhas_tarefas", "busca_global"):
        return banco_falso_hoje.chamar(funcao, token, **p)
    if funcao.startswith(("negocio", "funil_")):
        return banco_falso_funil.chamar(funcao, token, **p)
    if funcao.startswith(("contato_pessoa", "contatos_pessoas", "anexo")):
        return banco_falso_pessoas.chamar(funcao, token, **p)
    return PROXIMO_BASE[0](funcao, token, **p)


PROXIMO_BASE = [bf.chamar]


def instalar(proximo=None):
    """Liga o conector no banco simulado: provedor OAuth, ferramentas e a tela."""
    from kairos.claude import ferramentas, provedor
    from kairos.rotas import claude
    PROXIMO_BASE[0] = proximo or PROXIMO_BASE[0]
    PROXIMO[0] = _todas
    provedor.chamar = ferramentas.chamar = claude.chamar = chamar
