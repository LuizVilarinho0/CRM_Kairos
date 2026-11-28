"""Conversas (chat interno) no banco simulado: mesmo contrato da migração 037.

O PostgreSQL de verdade foi testado à parte (todas as migrações num PostgreSQL 17); aqui é o que a API e o site
precisam para os testes e para o servidor de demonstração.
"""
from datetime import datetime, timedelta, timezone

import banco_falso as bf
from kairos.banco import ErroCRM, SessaoExpirada

CONVERSAS: dict[int, dict] = {}
MEMBROS: dict[tuple[int, int], dict] = {}   # (conversa, usuário) -> {lida_ate, silenciada}
MENSAGENS: dict[int, dict] = {}
APELIDOS: dict[tuple[int, int], str] = {}   # migração 044: (dono, colega) -> apelido
APARELHOS: dict[str, dict] = {}   # avisos no celular (migração 038): endpoint -> {usuario_id, p256dh, auth}
PRESENCA: dict[str, tuple[int, int, datetime]] = {}   # migração 040: sessão -> (usuário, conversa, até quando)
EXTRAS: dict[int, dict] = {}   # pessoas só do chat (demonstração): id -> {nome, nome_perfil, cor_perfil, ativo}
SEM_MIGRACAO = {"ligada": True}
_seq = {"c": 0, "m": 0}
PROXIMO = [bf.chamar]
NAO_ACHOU = "Conversa não encontrada."


def _agora():
    return datetime.now(timezone.utc)


def _pessoas() -> dict[int, dict]:
    p = {u["id"]: {"id": u["id"], "nome": u["nome"], "ativo": u.get("ativo", True), "nome_perfil": u.get("nome_perfil"),
                   "cor_perfil": u.get("cor_perfil"), "foto": u.get("foto")} for u in bf.USUARIOS.values()}
    return p | EXTRAS


def _ativo(uid):
    return _pessoas().get(uid, {}).get("ativo", False)


def _equipe():
    cid = next((c["id"] for c in CONVERSAS.values() if c["tipo"] == "equipe"), None)
    if cid is None:
        cid = _nova("equipe", "Toda a equipe", None)
    return cid


def _nova(tipo, nome, por, par=None):
    _seq["c"] += 1
    CONVERSAS[_seq["c"]] = {"id": _seq["c"], "tipo": tipo, "nome": nome, "par": par, "criada_por": por,
                            "ultima_id": 0, "ultima_em": _agora()}
    return _seq["c"]


def _entrar_equipe(uid):
    cid = _equipe()
    MEMBROS.setdefault((cid, uid), {"lida_ate": CONVERSAS[cid]["ultima_id"], "silenciada": False,
                                    "desde": CONVERSAS[cid]["ultima_id"]})


def _conversa(uid, cid):
    if (cid, uid) not in MEMBROS or cid not in CONVERSAS:
        raise ErroCRM(NAO_ACHOU)
    return CONVERSAS[cid]


ARQUIVOS: dict[int, dict] = {}    # migração 041: id -> {mensagem_id, categoria, nome, tipo, tamanho, ..., dados}
ENQUETES: dict[int, dict] = {}    # mensagem_id -> {pergunta, opcoes, multipla, votos: [(usuario, opcao)]}
LIMITE_ARQ = {"imagem": 5, "video": 16}


def _arquivo_da(mid):
    return next((a for a in ARQUIVOS.values() if a["mensagem_id"] == mid), None)


def _msg_json(m):
    j = {"id": m["id"], "conversa_id": m["conversa_id"], "autor_id": m["autor_id"],
         "texto": None if m["apagada_em"] else m["texto"], "em": m["em"].isoformat(),
         "editada": m["editada_em"] is not None, "apagada": m["apagada_em"] is not None, "sistema": m["sistema"],
         "tipo": m.get("tipo", "texto")}
    if m["apagada_em"]:
        return j
    a = _arquivo_da(m["id"]) if j["tipo"] == "arquivo" else None
    if a:
        j["arquivo"] = {k: a[k] for k in ("id", "categoria", "nome", "tipo", "tamanho", "largura", "altura", "duracao_ms")}
    e = ENQUETES.get(m["id"]) if j["tipo"] == "enquete" else None
    if e:
        j["enquete"] = {"pergunta": e["pergunta"], "opcoes": e["opcoes"], "multipla": e["multipla"],
                        "votos": [{"usuario_id": x, "opcao": o} for x, o in e["votos"]]}
    return j


def resumo(m) -> str:
    if m.get("tipo") == "enquete":
        return "Enquete: " + ENQUETES[m["id"]]["pergunta"]
    if m.get("tipo") == "arquivo":
        a = _arquivo_da(m["id"])
        d = a["duracao_ms"] or 0
        r = {"imagem": "Foto", "video": "Vídeo", "voz": f"Mensagem de voz ({d // 60000}:{(d // 1000) % 60:02d})",
             "audio": f"Áudio: {a['nome']}"}.get(a["categoria"], f"Documento: {a['nome']}")
        return r + (f": {m['texto']}" if m["texto"] else "")
    return m["texto"]


def _msgs(cid):
    return sorted((m for m in MENSAGENS.values() if m["conversa_id"] == cid), key=lambda m: m["id"])


ESTADOS: dict[int, str] = {}   # migração 043 (demonstração): usuário -> online/ausente/offline (padrão: offline)
VISTOS: dict[int, str] = {}


def presenca(eu_id: int) -> dict:
    ids = [x["id"] for x in _pessoas().values() if x["ativo"]]
    estados = {str(i): ("online" if i == eu_id else ESTADOS.get(i, "offline")) for i in ids}
    return {"estados": estados, "vistos": {str(i): VISTOS[i] for i in ids if estados[str(i)] == "offline" and i in VISTOS}}


def _visiveis(uid, cid):
    """Migração 042: quem entrou depois só vê as mensagens a partir de quando entrou."""
    desde = MEMBROS.get((cid, uid), {}).get("desde", 0)
    return [m for m in _msgs(cid) if m["id"] > desde]


def _nao_lidas(uid, cid):
    lida = MEMBROS[(cid, uid)]["lida_ate"]
    return sum(1 for m in _msgs(cid) if m["id"] > lida and m["autor_id"] != uid and not m["apagada_em"])


def _membros(cid):
    c = CONVERSAS[cid]
    return sorted(u for (k, u) in MEMBROS if k == cid and (c["tipo"] != "equipe" or _ativo(u)))


def _conversa_json(u, c):
    m = MEMBROS[(c["id"], u["id"])]
    ult = (_visiveis(u["id"], c["id"]) or [None])[-1]
    uj = None
    if ult:
        uj = _msg_json(ult) | {"texto": None if ult["apagada_em"] else ult["texto"][:200]}
    return {"id": c["id"], "tipo": c["tipo"], "nome": c["nome"], "criada_por": c["criada_por"],
            "foto_em": c.get("foto_em") if c.get("foto") else None,
            "ultima_em": c["ultima_em"].isoformat(), "membros": _membros(c["id"]),
            "pode_editar": c["tipo"] == "grupo" and (c["criada_por"] == u["id"] or u["perfil"] == "gestor"),
            "silenciada": m["silenciada"], "lida_ate": m["lida_ate"], "nao_lidas": _nao_lidas(u["id"], c["id"]),
            "ultima": uj}


def _lidas(uid, cid):
    return [{"usuario_id": k[1], "lida_ate": v["lida_ate"]} for k, v in MEMBROS.items()
            if k[0] == cid and k[1] != uid and _ativo(k[1])]


def postar(cid, autor, texto, sistema=False, em=None, tipo="texto"):
    _seq["m"] += 1
    m = {"id": _seq["m"], "conversa_id": cid, "autor_id": autor, "texto": texto, "sistema": sistema,
         "em": em or _agora(), "editada_em": None, "apagada_em": None, "tipo": tipo, "mexida_em": None}
    MENSAGENS[m["id"]] = m
    c = CONVERSAS[cid]
    c["ultima_id"], c["ultima_em"] = max(c["ultima_id"], m["id"]), m["em"]
    if (cid, autor) in MEMBROS:
        MEMBROS[(cid, autor)]["lida_ate"] = max(MEMBROS[(cid, autor)]["lida_ate"], m["id"])
    return m


def _nomes(ids):
    n = sorted(_pessoas()[i]["nome"] for i in ids)
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " e " + n[-1]


def _texto(t):
    t = (t or "").strip(" \t\r\n")
    if not t:
        raise ErroCRM("Escreva a mensagem.")
    if len(t) > 4000:
        raise ErroCRM("Mensagem longa demais (máximo 4.000 caracteres).")
    return t


def _vale(a: dict) -> bool:
    """Aparelho guardado (dispositivo confiável ainda valendo) ou com a sessão ainda aberta (migração 039)."""
    login = next((k for k, x in bf.USUARIOS.items() if x["id"] == a["usuario_id"]), None)
    if a.get("dispositivo") and bf.DISPOSITIVOS.get(a["dispositivo"]) == login:
        return True
    s = bf.SESSOES.get(a.get("sessao") or "")
    return bool(s) and s["login"] == login and not s.get("pendente")


def direta(uid, outro):
    if outro == uid:
        raise ErroCRM("Escolha outra pessoa.")
    if not _ativo(outro):
        raise ErroCRM("Pessoa não encontrada.")
    par = f"{min(uid, outro)}:{max(uid, outro)}"
    cid = next((c["id"] for c in CONVERSAS.values() if c["par"] == par), None) or _nova("direta", None, uid, par)
    for x in (uid, outro):
        MEMBROS.setdefault((cid, x), {"lida_ate": 0, "silenciada": False})
    return cid


def grupo_salvar(u, ident, nome, membros):
    nome = (nome or "").strip()
    if not 1 <= len(nome) <= 60:
        raise ErroCRM("Dê um nome ao grupo (até 60 caracteres).")
    quer = None if membros is None else sorted({i for i in membros if _ativo(i) and i != u["id"]})
    if ident is None:
        if not quer:
            raise ErroCRM("Escolha pelo menos uma pessoa para o grupo.")
        cid = _nova("grupo", nome, u["id"])
        for x in [*quer, u["id"]]:
            MEMBROS[(cid, x)] = {"lida_ate": 0, "silenciada": False}
        postar(cid, u["id"], "criou o grupo", True)
        return cid
    c = _conversa(u["id"], ident)
    if c["tipo"] != "grupo":
        raise ErroCRM("Esta conversa não é um grupo.")
    if not (c["criada_por"] == u["id"] or u["perfil"] == "gestor"):
        raise ErroCRM("Só quem criou o grupo (ou um gestor) pode alterá-lo.")
    if nome != c["nome"]:
        c["nome"] = nome
        postar(ident, u["id"], f'mudou o nome do grupo para "{nome}"', True)
    if quer is not None:
        atuais = [k[1] for k in MEMBROS if k[0] == ident]
        entram = [x for x in quer if x not in atuais]
        saem = [x for x in atuais if x != u["id"] and x not in quer]
        for x in entram:
            MEMBROS[(ident, x)] = {"lida_ate": c["ultima_id"], "silenciada": False, "desde": c["ultima_id"]}   # 042
        if entram:
            postar(ident, u["id"], "adicionou " + _nomes(entram), True)
        for x in saem:
            MEMBROS.pop((ident, x))
        if saem:
            postar(ident, u["id"], "removeu " + _nomes(saem), True)
    return ident


def chamar(funcao, token=None, **p):
    v = {k: val for k, (_t, val) in p.items()}
    if not funcao.startswith(("chat_", "push_")):
        return PROXIMO[0](funcao, token, **p)
    bf.CHAMADAS.append(funcao)
    if not SEM_MIGRACAO["ligada"]:
        raise ErroCRM("O servidor ainda não foi atualizado para esta versão. Fale com o administrador.")
    u = bf._u(token)
    if not u.get("ativo", True):
        raise SessaoExpirada("Usuário desativado.")
    uid = u["id"]
    _entrar_equipe(uid)

    if funcao == "push_inscrever":
        # migração 039: guardado = o cookie do "confiar neste dispositivo" é desta pessoa
        guardado = bool(v.get("k")) and bf.DISPOSITIVOS.get(v["k"]) == u["login"]
        APARELHOS[v["e"]] = {"usuario_id": uid, "p256dh": v["p"], "auth": v["a"], "aparelho": v["d"],
                             "sessao": token, "dispositivo": v.get("k") if guardado else None}
        return guardado if "k" in v else None
    if funcao == "push_remover":
        if APARELHOS.get(v["e"], {}).get("usuario_id") == uid:
            APARELHOS.pop(v["e"])
        return None
    if funcao == "push_recusado":
        APARELHOS.pop(v["e"], None)
        return None
    if funcao == "chat_push_destinos":
        m = MENSAGENS.get(v["m"])
        if not m or m["autor_id"] != uid or m["sistema"] or m["apagada_em"]:
            return {"aparelhos": []}
        c = CONVERSAS[m["conversa_id"]]
        texto = resumo(m)
        texto = texto if len(texto) <= 300 else texto[:299] + "…"
        olhando = {x[0] for x in PRESENCA.values() if x[1] == c["id"] and x[2] > _agora()}
        quem = [k[1] for k, mm in MEMBROS.items() if k[0] == c["id"] and k[1] != uid and not mm["silenciada"] and _ativo(k[1])
                and k[1] not in olhando]
        return {"conversa_id": c["id"], "titulo": u["nome"] if c["tipo"] == "direta" else c["nome"],
                "texto": texto if c["tipo"] == "direta" else f"{u['nome']}: {texto}",
                "mensagem_id": m["id"], "aparelhos": [{"endpoint": e, "p256dh": a["p256dh"], "auth": a["auth"]}
                              for e, a in APARELHOS.items() if a["usuario_id"] in quem and _vale(a)]}
    if funcao == "chat_novidades" and "o" in p:   # 040: "estou olhando a conversa"
        if v["o"] and v["c"] is not None and (v["c"], uid) in MEMBROS:
            PRESENCA[token] = (uid, v["c"], _agora() + timedelta(seconds=12))
        else:
            PRESENCA.pop(token, None)
    if funcao == "chat_novidades":
        minhas = [(k[0], m) for k, m in MEMBROS.items() if k[1] == uid]
        r = {"nao_lidas": sum(_nao_lidas(uid, c) for c, m in minhas if not m["silenciada"]),
             "conversas": sum(1 for c, m in minhas if not m["silenciada"] and _nao_lidas(uid, c)),
             "ultima": max((CONVERSAS[c]["ultima_id"] for c, _m in minhas), default=0), "agora": _agora().isoformat()}
        novas = [x for c, m in minhas if not m["silenciada"]
                 for x in _msgs(c) if x["id"] > m["lida_ate"] and x["autor_id"] != uid and not x["apagada_em"]]
        aviso = max(novas, key=lambda x: x["id"], default=None)
        r["aviso"] = aviso and {"id": aviso["id"], "conversa_id": aviso["conversa_id"], "autor": _pessoas()[aviso["autor_id"]]["nome"],
                                "texto": resumo(aviso)[:140], "sistema": aviso["sistema"],
                                "grupo": CONVERSAS[aviso["conversa_id"]]["nome"]}
        if v["c"] is not None:
            if (v["c"], uid) not in MEMBROS:
                r["aberta"] = {"saiu": True}
            else:
                desde = datetime.fromisoformat(v["s"]) - timedelta(seconds=5) if v["s"] else _agora()
                ms = _visiveis(uid, v["c"])
                r["aberta"] = {"conversa_id": v["c"],
                               "mensagens": [_msg_json(x) for x in ms if x["id"] > (v["d"] or 0)][:200],
                               "alteradas": [_msg_json(x) for x in ms if x["id"] <= (v["d"] or 0)
                                             and max(x["editada_em"] or desde, x["apagada_em"] or desde,
                                                     x.get("mexida_em") or desde) > desde],
                               "lidas": _lidas(uid, v["c"])}
        if "o" in p:   # 043: presença de todo mundo (quem pergunta está online)
            r["presenca"] = presenca(uid)
        return r
    if funcao == "chat_conversas":
        cs = [c for c in CONVERSAS.values() if (c["id"], uid) in MEMBROS
              and (c["tipo"] != "direta" or c["ultima_id"] or c["criada_por"] == uid)]
        cs.sort(key=lambda c: (c["ultima_em"], c["id"]), reverse=True)
        return [_conversa_json(u, c) for c in cs]
    if funcao == "chat_pessoas":
        return sorted(({**x, "eu": x["id"] == uid, "foto": x["foto"] if x["ativo"] else None,
                        "apelido": APELIDOS.get((uid, x["id"]))} for x in _pessoas().values()),
                      key=lambda x: x["nome"])
    if funcao == "chat_mensagens":
        c = _conversa(uid, v["c"])
        ms = [x for x in _visiveis(uid, c["id"]) if v["a"] is None or x["id"] < v["a"]][-50:]
        return {"conversa": _conversa_json(u, c), "mensagens": [_msg_json(x) for x in ms],
                "tem_mais": bool(ms) and any(x["id"] < ms[0]["id"] for x in _visiveis(uid, c["id"])),
                "lidas": _lidas(uid, c["id"]), "agora": _agora().isoformat()}
    if funcao == "chat_lida":
        c = _conversa(uid, v["c"])
        m = MEMBROS[(c["id"], uid)]
        m["lida_ate"] = max(m["lida_ate"], min(v["a"] or 0, c["ultima_id"]))
        return None
    if funcao == "chat_enviar":
        c = _conversa(uid, v["c"])
        t = _texto(v["t"])
        if c["tipo"] == "direta" and any(not _ativo(k[1]) for k in MEMBROS if k[0] == c["id"] and k[1] != uid):
            raise ErroCRM("Esta pessoa não usa mais o Kairos.")
        limite = _agora() - timedelta(minutes=1)
        if sum(1 for x in MENSAGENS.values() if x["autor_id"] == uid and not x["sistema"] and x["em"] > limite) >= 30:
            raise ErroCRM("Muitas mensagens seguidas. Espere um minuto.")
        return _msg_json(postar(c["id"], uid, t))
    if funcao in ("chat_mensagem_editar", "chat_mensagem_apagar"):
        m = MENSAGENS.get(v["i"])
        acao = "editar" if funcao == "chat_mensagem_editar" else "apagar"
        if not m or m["autor_id"] != uid or m["sistema"] or (acao == "editar" and m["apagada_em"]):
            raise ErroCRM(f"Você só pode {acao} as suas mensagens.")
        _conversa(uid, m["conversa_id"])
        if acao == "editar":
            if m.get("tipo") == "enquete":
                raise ErroCRM("Enquete não se edita: apague e crie outra.")
            t = (v["t"] or "").strip() if m.get("tipo") == "arquivo" else _texto(v["t"])
            if t != m["texto"]:
                m["texto"], m["editada_em"] = t, _agora()
        elif not m["apagada_em"]:
            m["texto"], m["apagada_em"] = "", _agora()
            a = _arquivo_da(m["id"])
            if a:
                ARQUIVOS.pop(a["id"])
            ENQUETES.pop(m["id"], None)
        return _msg_json(m)
    if funcao in ("chat_arquivo_enviar", "chat_enquete_criar"):
        c = _conversa(uid, v["c"])
        if c["tipo"] == "direta" and any(not _ativo(k[1]) for k in MEMBROS if k[0] == c["id"] and k[1] != uid):
            raise ErroCRM("Esta pessoa não usa mais o Kairos.")
        if funcao == "chat_enquete_criar":
            opcoes = list(dict.fromkeys(o.strip() for o in v["o"] if o and o.strip()))
            if not 2 <= len(opcoes) <= 12:
                raise ErroCRM("A enquete precisa de 2 a 12 opções diferentes.")
            m = postar(c["id"], uid, "", tipo="enquete")
            ENQUETES[m["id"]] = {"pergunta": v["p"].strip(), "opcoes": opcoes, "multipla": bool(v["m"]), "votos": []}
            return _msg_json(m)
        mx = LIMITE_ARQ.get(v["g"], 10) * 1048576
        if len(v["b"]) > mx:
            raise ErroCRM(f"Arquivo grande demais (máximo {mx // 1048576} MB).")
        m = postar(c["id"], uid, (v["l"] or "").strip(), tipo="arquivo")
        _seq["a"] = _seq.get("a", 0) + 1
        ARQUIVOS[_seq["a"]] = {"id": _seq["a"], "mensagem_id": m["id"], "categoria": v["g"], "nome": v["n"], "tipo": v["t"],
                               "tamanho": len(v["b"]), "largura": v["w"], "altura": v["h"], "duracao_ms": v["d"], "dados": v["b"]}
        return _msg_json(m)
    if funcao in ("chat_arquivo", "chat_arquivo_pedaco"):
        a = ARQUIVOS.get(v["a"])
        cid_a = MENSAGENS[a["mensagem_id"]]["conversa_id"] if a else None
        if not a or (cid_a, uid) not in MEMBROS or a["mensagem_id"] not in {x["id"] for x in _visiveis(uid, cid_a)}:
            raise ErroCRM("Arquivo não encontrado.")
        if funcao == "chat_arquivo":
            return {k: a[k] for k in ("id", "categoria", "nome", "tipo", "tamanho")}
        return a["dados"][max(v["i"], 0): max(v["i"], 0) + max(v["t"], 0)]
    if funcao == "chat_votar":
        m = MENSAGENS.get(v["m"])
        if not m or m.get("tipo") != "enquete" or m["apagada_em"]:
            raise ErroCRM("Enquete não encontrada.")
        _conversa(uid, m["conversa_id"])
        if m["id"] <= MEMBROS[(m["conversa_id"], uid)].get("desde", 0):
            raise ErroCRM("Enquete não encontrada.")
        e = ENQUETES[m["id"]]
        ops = sorted(set(v["o"] or []))
        if any(o < 0 or o >= len(e["opcoes"]) for o in ops):
            raise ErroCRM("Opção inválida.")
        if not e["multipla"] and len(ops) > 1:
            raise ErroCRM("Nesta enquete só dá para escolher uma opção.")
        e["votos"] = [x for x in e["votos"] if x[0] != uid] + [(uid, o) for o in ops]
        m["mexida_em"] = _agora()
        return _msg_json(m)
    if funcao == "chat_grupo_foto":
        import base64
        c = _conversa(uid, v["c"])
        if c["tipo"] != "grupo":
            raise ErroCRM("Só grupos têm foto.")
        if not (c["criada_por"] == uid or u["perfil"] == "gestor"):
            raise ErroCRM("Só quem criou o grupo (ou um gestor) pode alterá-lo.")
        b = base64.b64decode(v["f"]) if v["f"] else None
        if b and not (b.startswith(b"\xff\xd8\xff") or b.startswith(b"\x89PNG")):
            raise ErroCRM("A foto precisa ser JPEG ou PNG.")
        c["foto"], c["foto_em"] = b, _agora().isoformat()
        postar(c["id"], uid, "tirou a foto do grupo" if b is None else "mudou a foto do grupo", True)
        return None
    if funcao == "chat_grupo_foto_dados":
        return _conversa(uid, v["c"]).get("foto")
    if funcao == "chat_apelido_definir":
        if v["u"] == uid:
            raise ErroCRM("O apelido é para os colegas, não para você.")
        a = " ".join((v["a"] or "").split())
        if a:
            APELIDOS[(uid, v["u"])] = a
        else:
            APELIDOS.pop((uid, v["u"]), None)
        return None
    if funcao == "chat_direta":
        return direta(uid, v["u"])
    if funcao == "chat_grupo_salvar":
        return grupo_salvar(u, v["i"], v["n"], v["m"])
    if funcao == "chat_sair":
        c = _conversa(uid, v["c"])
        if c["tipo"] != "grupo":
            raise ErroCRM("Só dá para sair de grupos.")
        MEMBROS.pop((c["id"], uid))
        postar(c["id"], uid, "saiu do grupo", True)
        return None
    if funcao == "chat_silenciar":
        c = _conversa(uid, v["c"])
        MEMBROS[(c["id"], uid)]["silenciada"] = bool(v["s"])
        return None
    raise AssertionError(funcao)


def semear(login: str):
    """Demonstração: a equipe, uma conversa direta e um grupo, com mensagens de hoje e de ontem."""
    eu = bf.USUARIOS[login]
    pessoas = {7: ("Diego Prado", "Vendedor", "#0A66E8"), 8: ("Lívia Torres", "Vendedor", "#0A66E8"),
               9: ("Camila Rocha", "E-commerce", "#15803D")}
    for i, (nome, perfil, cor) in pessoas.items():
        EXTRAS[i] = {"id": i, "nome": nome, "ativo": True, "nome_perfil": perfil, "cor_perfil": cor, "foto": None}
    outros = [u["id"] for u in bf.USUARIOS.values() if u["id"] != eu["id"]] + list(pessoas)
    eq = _equipe()
    for x in [eu["id"], *outros]:
        MEMBROS.setdefault((eq, x), {"lida_ate": 0, "silenciada": False})
    agora = _agora()
    ontem = agora - timedelta(days=1)
    lt = bf.USUARIOS.get("beatriz", {}).get("id", 2)
    gestora = bf.USUARIOS.get("helena", {}).get("id", 5)
    for quem, texto, quando in [
        (gestora, "Bom dia, pessoal! Reunião de resultados sexta às 9h.", ontem.replace(hour=11, minute=2)),
        (7, "Fechei o pedido das coleiras da Plastimax, 40 peças.", ontem.replace(hour=17, minute=40)),
        (9, "Chegaram 3 pedidos pelo site hoje cedo, já passei para o faturamento.", agora - timedelta(minutes=95)),
        (8, "Alguém tem o catálogo novo de cartuchos em PDF?", agora - timedelta(minutes=34)),
    ]:
        postar(eq, quem, texto, em=quando)
    MEMBROS[(eq, eu["id"])]["lida_ate"] = _seq["m"] - 2   # as 2 últimas da equipe ficam "não lidas"

    outro = 7 if eu["id"] != 7 else lt
    d = direta(eu["id"], outro)
    for quem, texto, quando in [
        (outro, "Você já mandou a proposta da Metalúrgica Souza?", agora - timedelta(minutes=58)),
        (eu["id"], "Mandei ontem à tarde. Pediram prazo de 15 dias para a resistência tubular.", agora - timedelta(minutes=52)),
        (outro, "Boa. Se aprovarem, eu acompanho a entrega com eles.", agora - timedelta(minutes=12)),
    ]:
        postar(d, quem, texto, em=quando)

    g = grupo_salvar(eu, None, "Orçamentos SP", [outro, 8])
    for x in list(MENSAGENS.values()):
        if x["conversa_id"] == g:
            x["em"] = ontem.replace(hour=9, minute=15)
    CONVERSAS[g]["ultima_em"] = ontem.replace(hour=9, minute=15)
    for quem, texto, quando in [
        (8, "Cliente de Campinas pediu cotação de 12 resistências de cartucho 1/2 x 100 mm.", ontem.replace(hour=9, minute=20)),
        (eu["id"], "Pode passar para mim, eu atendo a região.", ontem.replace(hour=9, minute=31)),
    ]:
        postar(g, quem, texto, em=quando)
    semear_anexos(eu["id"], outro, d, eq)
    ESTADOS.update({outro: "online", 8: "ausente", 9: "offline"})
    VISTOS[9] = (agora - timedelta(hours=2, minutes=14)).isoformat()


def _png(w: int, h: int) -> bytes:
    """Uma imagem PNG de exemplo (degradê cinza-azulado com uma faixa), sem biblioteca de imagem."""
    import struct
    import zlib
    linhas = bytearray()
    for y in range(h):
        linhas.append(0)
        for x in range(w):
            faixa = abs(y - h * 0.55) < h * 0.08 and w * 0.15 < x < w * 0.85
            r, g, b = (200, 120, 60) if faixa else (60 + x * 90 // w, 80 + y * 80 // h, 110 + y * 90 // h)
            linhas += bytes((r, g, b))

    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(bytes(linhas), 6)) + bloco(b"IEND", b""))


def semear_anexos(eu_id: int, outro: int, direta_id: int, equipe_id: int):
    """Demonstração: foto, mensagem de voz, documento e enquete."""
    agora = _agora()

    def arquivo(cid, autor, categoria, nome, tipo, dados, legenda="", w=None, h=None, dur=None, quando=None):
        m = postar(cid, autor, legenda, em=quando, tipo="arquivo")
        _seq["a"] = _seq.get("a", 0) + 1
        ARQUIVOS[_seq["a"]] = {"id": _seq["a"], "mensagem_id": m["id"], "categoria": categoria, "nome": nome, "tipo": tipo,
                               "tamanho": len(dados), "largura": w, "altura": h, "duracao_ms": dur, "dados": dados}
    arquivo(direta_id, outro, "imagem", "resistencia.png", "image/png", _png(480, 360), "Foto da resistência que chegou amassada",
            480, 360, quando=agora - timedelta(minutes=9))
    arquivo(direta_id, eu_id, "voz", "mensagem-de-voz.m4a", "audio/mp4", b"\x00\x00\x00\x18ftypM4A " + b"0" * 4000,
            dur=14_000, quando=agora - timedelta(minutes=7))
    arquivo(direta_id, outro, "documento", "Proposta Metalúrgica Souza.pdf", "application/pdf", b"%PDF-1.7\n" + b"x" * 180_000,
            "Segue a proposta revisada", quando=agora - timedelta(minutes=5))
    m = postar(equipe_id, eu_id, "", em=agora - timedelta(minutes=3), tipo="enquete")
    ENQUETES[m["id"]] = {"pergunta": "Reunião de resultados: qual horário?", "opcoes": ["Sexta às 9h", "Sexta às 14h", "Segunda às 9h"],
                         "multipla": False, "votos": [(7, 0), (8, 0), (9, 1)]}


def instalar(proximo=None):
    from kairos.rotas import conversas
    PROXIMO[0] = proximo or PROXIMO[0]
    conversas.chamar = chamar
    from kairos.rotas import conversas_arquivos
    conversas_arquivos.chamar = chamar
