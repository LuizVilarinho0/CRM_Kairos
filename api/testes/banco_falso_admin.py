"""Administração no banco simulado: usuários, perfis, fotos, senhas, SPC, 2 etapas, relatório SPC e painel do gestor.
Por cima de banco_falso_atividades (que já cobre todas as outras telas)."""
import json
from datetime import date

import banco_falso as bf
import banco_falso_atividades as ba
from kairos.banco import ErroCRM

TELAS_GESTOR = ["dashboard", "relatorio", "ultimas", "carteira", "oportunidades", "campanhas", "metas", "spc"]
TELAS_VENDEDOR = ["dashboard", "relatorio", "ultimas", "carteira", "oportunidades", "contatos", "campanhas"]

bf.USUARIOS["admin"] = {"id": 1, "login": "admin", "nome": "Administrador", "senha": "Admin-Demo-2026x",
                        "perfil": "gestor", "nome_perfil": "Administrador", "cor_perfil": "#6D28D9", "foto": None,
                        "telas": TELAS_GESTOR[:7] + ["usuarios", "spc"], "trocar_senha": False}

PERFIS = {
    1: {"id": 1, "nome": "Administrador", "tipo": "gestor", "sistema": "admin", "cor": "#6D28D9",
        "telas": TELAS_GESTOR[:7] + ["usuarios", "spc"]},
    2: {"id": 2, "nome": "Vendedor", "tipo": "vendedor", "sistema": "vendedor", "cor": "#0A66E8", "telas": TELAS_VENDEDOR},
    3: {"id": 3, "nome": "Gestor", "tipo": "gestor", "sistema": None, "cor": "#64748B", "telas": TELAS_GESTOR},
    4: {"id": 4, "nome": "E-commerce", "tipo": "gestor", "sistema": None, "cor": "#15803D",
        "telas": ["dashboard", "relatorio", "ultimas", "carteira"]},
}
CONTAS = {   # id -> cadastro (o que crm.usuarios_listar devolve)
    1: {"login": "admin", "nome": "Administrador", "perfil_id": 1, "vendedor_id": None, "ativo": True, "spc": True,
        "telas_mais": [], "telas_menos": [], "foto": None, "trocar_senha": False, "ultimo_acesso": "2026-11-10T09:12:00-03:00"},
    2: {"login": "beatriz", "nome": "Beatriz Moura", "perfil_id": 2, "vendedor_id": 3, "ativo": True, "spc": False,
        "telas_mais": [], "telas_menos": [], "foto": None, "trocar_senha": False, "ultimo_acesso": "2026-11-10T08:40:00-03:00"},
    5: {"login": "helena", "nome": "Helena Duarte", "perfil_id": 3, "vendedor_id": None, "ativo": True, "spc": True,
        "telas_mais": [], "telas_menos": [], "foto": None, "trocar_senha": False, "ultimo_acesso": "2026-11-09T17:02:00-03:00"},
    11: {"login": "zaine", "nome": "Zaine", "perfil_id": 4, "vendedor_id": None, "ativo": True, "spc": True,
         "telas_mais": ["spc"], "telas_menos": [], "foto": None, "trocar_senha": True, "ultimo_acesso": None},
}
MFA_ATIVO = {1: "2026-11-09T10:00:00-03:00", 2: "2026-11-09T10:05:00-03:00"}
VENDEDORES = [{"id": 3, "nome": "BEATRIZ MOURA", "ativo": True, "codigo_erp": "3", "tem_acesso": True},
              {"id": 4, "nome": "DIEGO PRADO", "ativo": True, "codigo_erp": "4", "tem_acesso": False},
              {"id": 6, "nome": "LIVIA TORRES", "ativo": True, "codigo_erp": "6", "tem_acesso": False}]


LIBERACOES = {}   # id -> liberação de horário


def _admin(token):
    u = bf._u(token)
    if "usuarios" not in u["telas"]:
        raise ErroCRM("Você não tem acesso a esta tela.")
    return u


def _telas(c):
    p = PERFIS[c["perfil_id"]]
    base = p["telas"] if p["sistema"] == "admin" else [t for t in p["telas"]]
    return [t for t in dict.fromkeys(base + c["telas_mais"]) if t not in c["telas_menos"]]


def _lista():
    out = []
    for i, c in CONTAS.items():
        p = PERFIS[c["perfil_id"]]
        out.append({"id": i, "login": c["login"], "nome": c["nome"], "perfil": p["tipo"], "ativo": c["ativo"],
                    "trocar_senha": c["trocar_senha"], "bloqueado": False, "ultimo_acesso": c["ultimo_acesso"],
                    "pode_consultar_spc": c["spc"], "vendedor_id": c["vendedor_id"],
                    "vendedor": next((v["nome"] for v in VENDEDORES if v["id"] == c["vendedor_id"]), None),
                    "vendedor_ativo": True, "telas": _telas(c), "telas_mais": c["telas_mais"],
                    "telas_menos": c["telas_menos"], "admin": c["login"] == "admin", "perfil_id": p["id"],
                    "nome_perfil": p["nome"], "cor_perfil": p["cor"], "foto": c["foto"]})
    return out


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if funcao in ("usuarios_listar", "perfis_listar", "mfa_situacao", "usuario_salvar", "usuario_redefinir_senha",
                  "usuario_definir_ativo", "usuario_definir_spc", "perfil_salvar", "perfil_excluir", "mfa_redefinir",
                  "dispositivos_situacao", "dispositivos_revogar", "liberacoes_listar", "liberacao_criar",
                  "liberacao_cancelar", "recuperacoes_avisos", "recuperacoes_avisos_vistos"):
        bf.CHAMADAS.append(funcao)
        u = _admin(token)
        if funcao == "usuarios_listar":
            return _lista()
        if funcao == "perfis_listar":
            return [p | {"usuarios": sum(c["perfil_id"] == p["id"] for c in CONTAS.values())} for p in PERFIS.values()]
        if funcao == "mfa_situacao":
            return {str(k): x for k, x in MFA_ATIVO.items()}
        if funcao == "usuario_salvar":
            d = json.loads(v["d"])
            perfil = PERFIS.get(d["perfil_id"])
            if not perfil or perfil["sistema"] == "admin":
                raise ErroCRM("Escolha o perfil do usuário.")
            if any(c["login"] == d["login"] and i != v["i"] for i, c in CONTAS.items()):
                raise ErroCRM(f'O usuário (login) "{d["login"]}" já existe.')
            if perfil["tipo"] == "vendedor" and not d.get("vendedor_id"):
                raise ErroCRM("Escolha a carteira (vendedor do ERP) deste usuário.")
            if v["i"] is None and len(d.get("senha") or "") < 12:
                raise ErroCRM("A senha precisa ter pelo menos 12 caracteres.")
            uid = v["i"] or max(CONTAS) + 1
            atual = CONTAS.get(uid, {"ativo": True, "foto": None, "trocar_senha": True, "ultimo_acesso": None})
            marcadas = d.get("telas")
            base = perfil["telas"]
            CONTAS[uid] = atual | {"login": d["login"], "nome": d["nome"], "perfil_id": perfil["id"],
                                   "vendedor_id": d.get("vendedor_id") if perfil["tipo"] == "vendedor" else None,
                                   "spc": d.get("pode_consultar_spc", False),
                                   "telas_mais": [t for t in (marcadas or []) if t not in base] if marcadas is not None else atual.get("telas_mais", []),
                                   "telas_menos": [t for t in base if marcadas is not None and t not in marcadas] if marcadas is not None else atual.get("telas_menos", [])}
            return uid
        if funcao == "usuario_redefinir_senha":
            if len(v["s"]) < 12:
                raise ErroCRM("A senha precisa ter pelo menos 12 caracteres.")
            CONTAS[v["i"]]["trocar_senha"] = v["i"] != u["id"]
            return None
        if funcao == "usuario_definir_ativo":
            if CONTAS[v["i"]]["login"] == "admin" or v["i"] == u["id"]:
                raise ErroCRM("Não é possível desativar o administrador nem a sua própria conta.")
            CONTAS[v["i"]]["ativo"] = v["a"]
            return None
        if funcao == "usuario_definir_spc":
            if CONTAS[v["i"]]["login"] == "admin":
                raise ErroCRM("O administrador sempre pode consultar o SPC.")
            CONTAS[v["i"]]["spc"] = v["p"]
            return None
        if funcao == "perfil_salvar":
            d = json.loads(v["d"])
            if v["i"] and PERFIS[v["i"]]["sistema"]:
                PERFIS[v["i"]]["cor"] = d["cor"].upper()
                return v["i"]
            if not d["nome"].strip():
                raise ErroCRM("Informe o nome do perfil (até 40 caracteres).")
            if not d["telas"]:
                raise ErroCRM("Marque pelo menos uma tela.")
            pid = v["i"] or max(PERFIS) + 1
            PERFIS[pid] = {"id": pid, "nome": d["nome"].strip(), "tipo": "gestor", "sistema": None,
                           "cor": d["cor"].upper(), "telas": [t for t in TELAS_GESTOR if t in d["telas"]]}
            return pid
        if funcao == "perfil_excluir":
            p_ = PERFIS[v["i"]]
            if p_["sistema"]:
                raise ErroCRM(f'O perfil "{p_["nome"]}" é padrão do sistema e não pode ser excluído.')
            if any(c["perfil_id"] == v["i"] for c in CONTAS.values()):
                raise ErroCRM(f'O perfil "{p_["nome"]}" tem usuários. Passe-os para outro perfil antes de excluir.')
            del PERFIS[v["i"]]
            return None
        if funcao == "mfa_redefinir":
            MFA_ATIVO.pop(v["i"], None)
            return None
        if funcao == "recuperacoes_avisos":
            return list(bf.AVISOS_SENHA)
        if funcao == "recuperacoes_avisos_vistos":
            bf.AVISOS_SENHA.clear()
            return None
        if funcao == "dispositivos_situacao":
            n = {}
            for login in bf.DISPOSITIVOS.values():
                i = next(k for k, c in CONTAS.items() if c["login"] == login)
                n[str(i)] = n.get(str(i), 0) + 1
            return n
        if funcao == "dispositivos_revogar":
            login = CONTAS[v["i"]]["login"]
            for t in [t for t, x in bf.DISPOSITIVOS.items() if x == login]:
                del bf.DISPOSITIVOS[t]
            return None
        if funcao == "liberacoes_listar":
            return {"agora": "2026-11-10T17:45:00-03:00",
                    "expediente": {"inicio": 480, "fim": 1080, "aviso_minutos": 20,
                                   "texto": "Segunda a sexta, das 8h às 18h"},
                    "liberacoes": list(LIBERACOES.values())}
        if funcao == "liberacao_criar":
            c = CONTAS.get(v["u"])
            if not c:
                raise ErroCRM("Usuário não encontrado.")
            if c["login"] == "admin":
                raise ErroCRM("O administrador não tem limite de horário.")
            if v["b"] <= v["a"]:
                raise ErroCRM("O horário final precisa ser depois do inicial.")
            lid = max(LIBERACOES, default=0) + 1
            LIBERACOES[lid] = {"id": lid, "usuario_id": v["u"], "nome": c["nome"], "login": c["login"], "foto": None,
                               "cor_perfil": PERFIS[c["perfil_id"]]["cor"],
                               "inicio": f'{v["d"].isoformat()}T{v["a"]}:00-03:00',
                               "fim": f'{v["d"].isoformat()}T{v["b"]}:00-03:00', "motivo": v["m"],
                               "criada_em": "2026-11-10T17:40:00-03:00", "criada_por": u["nome"], "situacao": "agendada"}
            return lid
        if funcao == "liberacao_cancelar":
            if not LIBERACOES.pop(v["i"], None):
                raise ErroCRM("Liberação não encontrada.")
            return None
    if funcao == "usuario_foto_definir":
        bf.CHAMADAS.append(funcao)
        u = bf._u(token)
        if v["i"] != u["id"] and "usuarios" not in u["telas"]:
            raise ErroCRM("Você só pode trocar a sua própria foto.")
        # como o PostgreSQL devolve (encode(..., 'base64')): quebra de linha a cada 76 caracteres
        f = "\n".join(v["f"][i:i + 76] for i in range(0, len(v["f"]), 76)) if v["f"] else None
        if v["i"] in CONTAS:
            CONTAS[v["i"]]["foto"] = f
        for x in bf.USUARIOS.values():
            if x["id"] == v["i"]:
                x["foto"] = f
        return None
    if funcao == "vendedores_listar":
        bf.CHAMADAS.append(funcao)
        bf._u(token)
        return VENDEDORES
    if funcao == "spc_relatorio":
        bf.CHAMADAS.append(funcao)
        if "spc" not in bf._u(token)["telas"]:
            raise ErroCRM("Você não tem acesso a esta tela.")
        return {"usadas_mes": 7, "limite": 50, "custo_mes": 24.5, "consultas": [
            {"consulta_id": 3, "em": "2026-11-10T09:40:00-03:00", "origem": "simulado", "status": "ok", "score": 712,
             "faixa": "Bom", "telefone": None, "email": None, "erro": None, "simulado": True, "por": "Beatriz Moura",
             "cliente_codigo": 625871, "motivo": "Venda a prazo", "custo": 3.5, "cpf": "123.***.***-09"},
            {"consulta_id": 2, "em": "2026-11-08T15:02:00-03:00", "origem": "cache", "status": "ok", "score": 455,
             "faixa": "Regular", "telefone": None, "email": None, "erro": None, "simulado": True, "por": "Helena Duarte",
             "cliente_codigo": 625871, "motivo": "Reaproveitada", "custo": 0, "cpf": "123.***.***-09"}]}
    if funcao == "painel_gestor":
        bf.CHAMADAS.append(funcao)
        if bf._u(token)["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        return {"total": 1240, "com_vendedor": 980,
                "oportunidades": {"total": 260, "livres": 231, "com_contato": 29},
                "receita": {"sugestoes": 42, "atualizados": 118, "sem_contato": 37, "irregulares": 9},
                "por_vendedor": [{"id": 3, "nome": "BEATRIZ MOURA", "clientes": 352, "revisar": 12, "sem_comprar_90": 88,
                                  "retorno_atrasado": 4, "oportunidades_marcadas": 1},
                                 {"id": 4, "nome": "DIEGO PRADO", "clientes": 318, "revisar": 7, "sem_comprar_90": 61,
                                  "retorno_atrasado": 9, "oportunidades_marcadas": 3},
                                 {"id": 6, "nome": "LIVIA TORRES", "clientes": 310, "revisar": 15, "sem_comprar_90": 70,
                                  "retorno_atrasado": 2, "oportunidades_marcadas": 0}],
                "sync": {"dados_simulados": True, "ultima_ok": {"concluida_em": date.today().isoformat() + "T07:30:00-03:00"}}}
    if funcao == "cliente_definir_categoria":
        bf.CHAMADAS.append(funcao)
        if bf._u(token)["perfil"] != "gestor":
            raise ErroCRM("Apenas o gestor pode fazer isso.")
        import banco_falso_clientes as bc
        c = bc.CLIENTES.get(v["c"]) or bc.OPORTUNIDADES.get(v["c"])
        if not c:
            raise ErroCRM("Cliente não encontrado.")
        c["categoria"] = v["k"] or "geral"
        return None
    return ba.chamar(funcao, token, **p)


def instalar(com_exemplos=False):
    """Liga o banco simulado (com administração) em TODAS as rotas."""
    import kairos.rotas as r
    from kairos.rotas import admin, atividades, campanhas, clientes, oportunidades, painel, sessao, vendas  # noqa: F401
    for m in (admin, atividades, campanhas, clientes, oportunidades, painel, sessao, vendas):
        m.chamar = chamar
    if com_exemplos:
        ba.semear()
    return r
