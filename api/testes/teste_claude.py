"""Conector do Claude (MCP + OAuth, migração 035) de ponta a ponta, com o banco simulado.  Rodar: testar.bat

Faz o papel do Claude: registra o programa, pede autorização, a pessoa aprova na tela do Kairos, troca o código
por tokens (PKCE), chama as ferramentas, renova o token e, no fim, a pessoa desliga a conexão.
"""
import base64
import hashlib
import json
import secrets
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_atividades as ba  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402

bl.instalar(com_exemplos=True)
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
RETORNO = "https://claude.ai/api/mcp/auth_callback"
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def mcp(c, token, metodo, params=None, ident=1):
    r = c.post("/mcp", headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                                "Content-Type": "application/json", "MCP-Protocol-Version": "2025-11-25"},
               json={"jsonrpc": "2.0", "id": ident, "method": metodo, "params": params or {}})
    return r


def iniciar(c, token):
    return mcp(c, token, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                        "clientInfo": {"name": "teste", "version": "1"}})


def ferramenta(c, token, nome, args):
    r = mcp(c, token, "tools/call", {"name": nome, "arguments": args}, ident=7)
    return r.status_code, (r.json().get("result") if r.status_code == 200 else None)


with TestClient(app, base_url=URL) as c:
    # ---------------------------------------------------------------- descoberta
    m = c.get("/.well-known/oauth-authorization-server")
    ok(m.status_code == 200 and m.json()["authorization_endpoint"] == f"{URL}/authorize" and "S256" in m.json()["code_challenge_methods_supported"],
       "metadados do servidor de autorização (PKCE S256)")
    pr = c.get("/.well-known/oauth-protected-resource/mcp")
    ok(pr.status_code == 200 and pr.json()["resource"] == f"{URL}/mcp", "metadados do recurso protegido /mcp")
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    ok(r.status_code == 401 and "resource_metadata" in r.headers.get("www-authenticate", ""), "/mcp sem token -> 401 com o caminho do login")
    ok(mcp(c, "token-inventado-" + "x" * 30, "tools/list").status_code == 401, "/mcp com token inventado -> 401")
    ok(c.get("/.well-known/openid-configuration").status_code == 404, "outros .well-known -> 404 (não devolve a página do site)")

    # ---------------------------------------------------------------- registro do programa
    r = c.post("/register", json={"redirect_uris": ["http://site-malicioso.com/cb"], "client_name": "X", "token_endpoint_auth_method": "none"})
    ok(r.status_code == 400, "registro com retorno http (fora do localhost) -> recusado")
    r = c.post("/register", json={"redirect_uris": [RETORNO], "client_name": "Claude", "token_endpoint_auth_method": "none",
                                  "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})
    ok(r.status_code == 201 and r.json()["client_id"], "registro do Claude")
    cid = r.json()["client_id"]

    # ---------------------------------------------------------------- autorização (PKCE)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    q = {"response_type": "code", "client_id": cid, "redirect_uri": RETORNO, "code_challenge": challenge,
         "code_challenge_method": "S256", "state": "estado123", "resource": f"{URL}/mcp"}
    r = c.get("/authorize", params=q, follow_redirects=False)
    destino = r.headers.get("location", "")
    ok(r.status_code in (302, 303, 307) and destino.startswith(f"{URL}/conectar-ia?pedido="), "authorize leva para a tela de aprovação do Kairos")
    pid = parse_qs(urlparse(destino).query)["pedido"][0]
    ok(c.get("/authorize", params=q | {"redirect_uri": "https://outro.com/cb"}, follow_redirects=False).status_code == 400,
       "retorno diferente do registrado -> recusado")

    # a pessoa precisa estar logada
    ok(c.get(f"/api/claude/pedido/{pid}").status_code == 401, "tela de aprovação sem login -> 401")
    tk = "c7" * 32
    banco_falso.SESSOES[tk] = {"login": "beatriz", "pendente": False}
    c.cookies.set("kairos_sessao", tk)
    info = c.get(f"/api/claude/pedido/{pid}").json()
    ok(info["programa"] == "Claude" and info["destino"] == "claude.ai" and info["usuario"].startswith("Bea"), "tela mostra programa, destino e quem conecta")
    ok(c.post(f"/api/claude/pedido/{pid}/aprovar").status_code == 403, "aprovar sem anti-CSRF -> 403")
    r = c.post(f"/api/claude/pedido/{pid}/aprovar", headers=H)
    volta = urlparse(r.json()["redirect"])
    qs = parse_qs(volta.query)
    ok(r.status_code == 200 and f"{volta.scheme}://{volta.netloc}{volta.path}" == RETORNO and qs["state"] == ["estado123"] and qs["code"],
       "aprovar devolve para o Claude com código e state")
    codigo = qs["code"][0]
    ok(c.post(f"/api/claude/pedido/{pid}/aprovar", headers=H).status_code == 400, "pedido não pode ser aprovado duas vezes")

    # ---------------------------------------------------------------- código -> tokens
    tok = {"grant_type": "authorization_code", "code": codigo, "redirect_uri": RETORNO, "client_id": cid}
    ok(c.post("/token", data=tok | {"code_verifier": "errado" * 10}).status_code == 400, "PKCE errado -> recusado")
    r = c.post("/token", data=tok | {"code_verifier": verifier})
    t = r.json()
    ok(r.status_code == 200 and t["access_token"] and t["refresh_token"] and t["expires_in"] == 3600, "troca do código por tokens")
    ok(c.post("/token", data=tok | {"code_verifier": verifier}).status_code == 400, "código não vale duas vezes")
    acesso = t["access_token"]

    # ---------------------------------------------------------------- ferramentas (como a Beatriz)
    c.cookies.clear()
    r = iniciar(c, acesso)
    ok(r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "Kairos", "initialize com o token")
    nomes = [f["name"] for f in mcp(c, acesso, "tools/list").json()["result"]["tools"]]
    ok({"buscar", "ficha_cliente", "minhas_tarefas", "carteira", "negocios", "criar_tarefa", "registrar_nota", "criar_negocio"} <= set(nomes),
       f"ferramentas: {len(nomes)}")
    st, res = ferramenta(c, acesso, "buscar", {"texto": "brisa"})
    ok(st == 200 and not res.get("isError") and "BRISA" in json.dumps(res), "buscar acha o cliente")
    st, res = ferramenta(c, acesso, "ficha_cliente", {"codigo": 555937})
    ok(not res.get("isError") and "compras_recentes" in json.dumps(res), "ficha do cliente")
    st, res = ferramenta(c, acesso, "ficha_cliente", {"codigo": 999})
    ok(res.get("isError") and "carteira" in json.dumps(res, ensure_ascii=False), "cliente fora da carteira -> erro claro")
    st, res = ferramenta(c, acesso, "carteira", {"filtro": "prioridade", "limite": 3})
    ok(not res.get("isError") and "BRISA FORTE" in json.dumps(res) and "prioridade" in json.dumps(res), "carteira por prioridade")
    antes = len(ba.ATIVIDADES)
    st, res = ferramenta(c, acesso, "criar_tarefa", {"cliente_codigo": 555937, "titulo": "Ligar sobre a proposta", "prazo": "2026-12-01"})
    nova = max(ba.ATIVIDADES.values(), key=lambda a: a["id"]) if ba.ATIVIDADES else {}
    ok(not res.get("isError") and len(ba.ATIVIDADES) == antes + 1 and nova.get("responsavel_id") == banco_falso.USUARIOS["beatriz"]["id"],
       "criar tarefa (responsável: a pessoa conectada)")
    st, res = ferramenta(c, acesso, "minhas_tarefas", {"dias": 30})
    ok(not res.get("isError") and "Ligar sobre a proposta" in json.dumps(res, ensure_ascii=False), "a tarefa aparece em minhas tarefas")
    st, res = ferramenta(c, acesso, "criar_negocio", {"titulo": "Coleiras", "cliente_codigo": 555937, "valor": 15000})
    ok(not res.get("isError"), "criar negócio")
    st, res = ferramenta(c, acesso, "negocios", {})
    ok(not res.get("isError") and "Coleiras" in json.dumps(res), "listar negócios")
    st, res = ferramenta(c, acesso, "criar_negocio", {"titulo": "X"})
    ok(res.get("isError"), "criar negócio sem cliente nem lead -> erro")

    # ---------------------------------------------------------------- renovação
    r = c.post("/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": cid})
    t2 = r.json()
    ok(r.status_code == 200 and t2["access_token"] != acesso and t2["refresh_token"] != t["refresh_token"], "renovação troca os dois tokens")
    ok(c.post("/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": cid}).status_code == 400,
       "token de renovação antigo não vale mais")
    ok(iniciar(c, acesso).status_code == 401 and iniciar(c, t2["access_token"]).status_code == 200, "token de acesso antigo cai; o novo vale")

    # ---------------------------------------------------------------- a pessoa desliga
    c.cookies.set("kairos_sessao", tk)
    lst = c.get("/api/claude/conexoes").json()
    ok(len(lst) == 1 and lst[0]["programa"] == "Claude" and lst[0]["ativa"], "conexão aparece na tela")
    ok(c.post(f"/api/claude/conexoes/{lst[0]['id']}/desligar", headers=H).status_code == 200, "desligar a conexão")
    c.cookies.clear()
    ok(iniciar(c, t2["access_token"]).status_code == 401, "depois de desligada, o Claude não entra mais")
    ok(c.post("/token", data={"grant_type": "refresh_token", "refresh_token": t2["refresh_token"], "client_id": cid}).status_code == 400,
       "nem renova")
    ok(c.get("/api/claude/info", cookies={"kairos_sessao": tk}).json()["endereco"] == f"{URL}/mcp", "endereço para colar no Claude")
    ok("/mcp" not in c.get("/").text[:50] and c.get("/").status_code in (200, 503), "o site continua respondendo na raiz")

    # ---------------------------------------------------------------- outra IA: ChatGPT (registro sem nome)
    RET_GPT = "https://chatgpt.com/connector_platform_oauth_redirect"
    r = c.post("/register", json={"redirect_uris": [RET_GPT], "token_endpoint_auth_method": "none",
                                  "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})
    ok(r.status_code == 201, "registro do ChatGPT (sem nome)")
    cid_gpt = r.json()["client_id"]
    v2 = secrets.token_urlsafe(48)
    ch2 = base64.urlsafe_b64encode(hashlib.sha256(v2.encode()).digest()).decode().rstrip("=")
    r = c.get("/authorize", params={"response_type": "code", "client_id": cid_gpt, "redirect_uri": RET_GPT, "code_challenge": ch2,
                                    "code_challenge_method": "S256", "state": "gpt", "resource": f"{URL}/mcp"}, follow_redirects=False)
    pid2 = parse_qs(urlparse(r.headers.get("location", "")).query).get("pedido", [""])[0]
    c.cookies.set("kairos_sessao", tk)
    info2 = c.get(f"/api/claude/pedido/{pid2}").json()
    ok(info2.get("programa") == "ChatGPT" and info2.get("destino") == "chatgpt.com", "ChatGPT: a tela mostra o nome certo, pelo site de retorno")
    r = c.post(f"/api/claude/pedido/{pid2}/aprovar", headers=H)
    cod2 = parse_qs(urlparse(r.json()["redirect"]).query)["code"][0]
    t3 = c.post("/token", data={"grant_type": "authorization_code", "code": cod2, "redirect_uri": RET_GPT, "client_id": cid_gpt,
                                "code_verifier": v2}).json()
    c.cookies.clear()
    ok(iniciar(c, t3["access_token"]).status_code == 200, "ChatGPT entra no /mcp com o token dele")
    ok(any(x["programa"] == "ChatGPT" for x in c.get("/api/claude/conexoes", cookies={"kairos_sessao": tk}).json()),
       "a conexão do ChatGPT aparece na tela")

    from kairos.claude.provedor import nome_programa
    ok(nome_programa("Claude", "https://claude.ai/x") == "Claude" and nome_programa(None, "https://gemini.google.com/cb") == "Gemini"
       and nome_programa("", "http://127.0.0.1:3333/cb") == "Assistente de IA neste computador"
       and nome_programa(None, "https://app.exemplo.com/cb") == "Assistente de IA", "nome do assistente: registrado, pelo site ou genérico")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
