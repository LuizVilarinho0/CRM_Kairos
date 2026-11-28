"""Banco simulado para testar a API sem o PostgreSQL (o mesmo contrato das funções crm.*)."""
import secrets
from datetime import date, datetime, timedelta, timezone

from kairos.banco import ErroCRM, SessaoExpirada

USUARIOS = {"beatriz": {"id": 2, "login": "beatriz", "nome": "Beatriz Moura", "senha": "Cafe-com-leite-9h",
                        "perfil": "vendedor", "nome_perfil": "Vendedor", "cor_perfil": "#0A66E8", "foto": None,
                        "telas": ["dashboard", "relatorio", "ultimas", "carteira", "oportunidades", "contatos",
                                  "campanhas"],
                        "trocar_senha": False},
            "helena": {"id": 5, "login": "helena", "nome": "Helena Duarte", "senha": "Gestao-forte-2026",
                      "perfil": "gestor", "nome_perfil": "Gestor", "cor_perfil": "#64748B", "foto": None,
                      "telas": ["dashboard", "relatorio", "ultimas", "carteira", "oportunidades", "campanhas", "metas",
                                "spc"],
                      "trocar_senha": False}}
SESSOES = {}   # token -> {login, pendente}
MFA = {}       # login -> {segredo_cifrado, ultimo_passo}
DISPOSITIVOS = {}      # token do dispositivo confiável -> login
FORA_DO_HORARIO = set()   # logins fora do horário de expediente (simula crm._fim_acesso)
RECUPERACOES = {}   # tíquete -> login
FALHAS = {}         # login -> códigos errados seguidos ("Esqueceu a senha?")
AVISOS_SENHA = []   # quem redefiniu a própria senha (o admin vê)
SEM_PAPEL_WEB = False   # simula a API ainda com o papel crm_app (recuperação sem permissão)
FIM_EM_MIN = None   # servidor_demo --fim-em: a sessão termina daqui a N minutos
MSG_HORARIO = "Fora do horário de expediente (seg–sex, 8h–18h). Contate o administrador."
CHAMADAS = []


def painel_falso(mes, vend):
    hoje = date.today()
    ini = mes or hoje.replace(day=1)
    dias = [ini + timedelta(days=i) for i in range(31) if (ini + timedelta(days=i)).month == ini.month]
    diario = [{"dia": d.isoformat(), "valor": 9000 + (d.day * 1371) % 14000} for d in dias
              if d.weekday() < 5 and d <= hoje]
    real = sum(x["valor"] for x in diario)
    meses = []
    for k in range(11, -1, -1):
        m = (ini.replace(day=1) - timedelta(days=30 * k)).replace(day=1)
        meses.append({"mes": m.isoformat(), "valor": real if k == 0 else 180000 + (k * 37000) % 90000,
                      "meta": 240000})
    return {"mes": ini.isoformat(), "hoje": hoje.isoformat(), "vendedor_id": 3 if vend else None, "meta": 240000,
            "realizado": real, "projecao": round(real / max(len(diario), 1) * 21, 2), "dias_uteis": 21,
            "dias_passados": len(diario), "por_dia_necessario": 7300.5, "mes_anterior": 198000,
            "mesmo_mes_ano_passado": 171500, "diario": diario, "meses": meses,
            "documentos": {"orcamento": {"qtd": 48, "valor": 612000}, "pedido": {"qtd": 27, "valor": 301000},
                           "faturado": {"qtd": 22, "valor": real}},
            "pedidos_em_aberto": {"qtd": 6, "valor": 58400},
            "ranking": [{"id": 3, "nome": "BEATRIZ MOURA", "meta": 60000, "realizado": 61200, "pct": 102.0,
                         "pct_projecao": 120},
                        {"id": 4, "nome": "DIEGO PRADO", "meta": 55000, "realizado": 41800, "pct": 76.0,
                         "pct_projecao": 90},
                        {"id": 6, "nome": "LIVIA TORRES", "meta": 50000, "realizado": 30500, "pct": 61.0,
                         "pct_projecao": 70},
                        {"id": 7, "nome": "CAMILA ROCHA", "pct": 48.5, "pct_projecao": 55}]}


FAVORITOS: dict[str, list[str]] = {}   # atalhos da Home (migração 027), por login


def _u(token, pendente_ok=False):
    s = SESSOES.get(token)
    if not s:
        raise SessaoExpirada("Sua sessão expirou. Entre novamente.")
    if s["login"] in FORA_DO_HORARIO:
        raise SessaoExpirada(MSG_HORARIO)
    if s["pendente"] and not pendente_ok:
        raise SessaoExpirada("Confirme o código de verificação para entrar.")
    return USUARIOS[s["login"]]


def _json(u):
    return {k: v for k, v in u.items() if k != "senha"}


def chamar(funcao, token=None, **p):
    CHAMADAS.append(funcao)
    v = {k: val for k, (_t, val) in p.items()}
    if funcao == "login_web":
        u = USUARIOS.get(v["l"])
        if not u or u["senha"] != v["s"]:
            return {"ok": False, "mensagem": "Usuário ou senha incorretos."}
        if u["login"] in FORA_DO_HORARIO:
            return {"ok": False, "mensagem": MSG_HORARIO}
        t = secrets.token_hex(32)
        SESSOES[t] = {"login": u["login"], "pendente": True}
        return {"ok": True, "token": t, "mfa_configurado": u["login"] in MFA, "usuario_id": u["id"],
                "login": u["login"], "nome": u["nome"]}
    if funcao == "logout":
        SESSOES.pop(token, None)
        return None
    if funcao == "mfa_segredo":
        return MFA.get(_u(token, True)["login"])
    if funcao == "mfa_definir":
        u = _u(token, True)
        if u["login"] in MFA:
            raise ErroCRM("já cadastrado")
        MFA[u["login"]] = {"segredo_cifrado": v["s"], "ultimo_passo": 0}
        return None
    if funcao == "mfa_concluir":
        u = _u(token, True)
        if MFA[u["login"]]["ultimo_passo"] >= v["p"]:
            raise ErroCRM("Este código já foi usado. Espere o próximo código no app autenticador.")
        MFA[u["login"]]["ultimo_passo"] = v["p"]
        SESSOES[token]["pendente"] = False
        return _json(u)
    if funcao == "mfa_falhou":
        _u(token, True)
        return None
    if funcao == "eu":
        return _json(_u(token))
    if funcao.startswith("recuperacao_"):
        if SEM_PAPEL_WEB:
            raise ErroCRM("Permissão negada.")
        if funcao == "recuperacao_iniciar":
            u = USUARIOS.get(v["l"])
            if not u:
                return {"ok": False, "mensagem": "Usuário ou código incorretos."}
            if FALHAS.get(u["login"], 0) >= 5:
                return {"ok": False, "mensagem": "Muitas tentativas erradas. Tente de novo em 15 min."}
            if u["login"] not in MFA:
                return {"ok": False, "mensagem": "Este usuário ainda não ativou a verificação em duas etapas. "
                                                 "Fale com o administrador para redefinir a senha."}
            if u["login"] in FORA_DO_HORARIO:
                return {"ok": False, "mensagem": MSG_HORARIO}
            return {"ok": True, "usuario_id": u["id"], "login": u["login"],
                    "segredo_cifrado": MFA[u["login"]]["segredo_cifrado"], "ultimo_passo": MFA[u["login"]]["ultimo_passo"]}
        login = next((x["login"] for x in USUARIOS.values() if x["id"] == v.get("u")), None)
        if funcao == "recuperacao_falhou":
            FALHAS[login] = FALHAS.get(login, 0) + 1
            return None
        if funcao == "recuperacao_autorizar":
            if MFA[login]["ultimo_passo"] >= v["p"]:
                raise ErroCRM("Este código já foi usado. Espere o próximo código no app autenticador.")
            MFA[login]["ultimo_passo"] = v["p"]
            FALHAS[login] = 0
            t = secrets.token_hex(32)
            RECUPERACOES[t] = login
            return t
        if funcao == "recuperacao_concluir":
            login = RECUPERACOES.pop(v["t"], None)
            if not login:
                raise ErroCRM("O tempo para criar a nova senha acabou. Comece de novo.")
            if len(v["n"]) < 12:
                RECUPERACOES[v["t"]] = login
                raise ErroCRM("A senha precisa ter pelo menos 12 caracteres.")
            USUARIOS[login]["senha"] = v["n"]
            for tk in [tk for tk, x in SESSOES.items() if x["login"] == login]:
                del SESSOES[tk]
            for tk in [tk for tk, x in DISPOSITIVOS.items() if x == login]:
                del DISPOSITIVOS[tk]
            AVISOS_SENHA.append({"id": USUARIOS[login]["id"], "nome": USUARIOS[login]["nome"], "login": login,
                                 "em": "2026-11-10T14:32:00-03:00"})
            return {"ok": True, "nome": USUARIOS[login]["nome"]}
    if funcao == "acesso_horario":
        u = _u(token)
        agora = datetime.now(timezone(timedelta(hours=-3))).replace(microsecond=0)
        fim = agora + timedelta(minutes=FIM_EM_MIN) if FIM_EM_MIN else agora.replace(hour=18, minute=0, second=0)
        return {"agora": agora.isoformat(), "aviso_minutos": 20,
                "encerra_em": None if u["login"] == "admin" else fim.isoformat()}
    if funcao == "dispositivo_confiar":
        u = _u(token)
        t = secrets.token_hex(32)
        DISPOSITIVOS[t] = u["login"]
        return t
    if funcao == "dispositivo_usar":
        u = _u(token, True)
        if not SESSOES[token]["pendente"]:
            raise ErroCRM("Verificação já concluída.")
        if DISPOSITIVOS.get(v["t"]) != u["login"] or u["login"] not in MFA:
            return None
        SESSOES[token]["pendente"] = False
        return _json(u)
    if funcao == "dashboard":
        _u(token)
        return painel_falso(v["m"], v["v"])
    if funcao == "atalhos_favoritos":
        u = _u(token)
        return [t for t in FAVORITOS.get(u["login"], []) if t in u["telas"]]
    if funcao == "atalhos_favoritos_definir":
        u = _u(token)
        if any(t not in u["telas"] for t in v["t"]):
            raise ErroCRM("Só dá para favoritar telas liberadas para você.")
        FAVORITOS[u["login"]] = list(dict.fromkeys(v["t"]))
        return FAVORITOS[u["login"]]
    if funcao == "vendedores_listar":
        return [{"id": 3, "nome": "BEATRIZ MOURA", "ativo": True}, {"id": 4, "nome": "DIEGO PRADO", "ativo": True}]
    raise AssertionError(funcao)


def instalar():
    import kairos.rotas.painel as pn
    import kairos.rotas.sessao as ss
    ss.chamar = pn.chamar = chamar
