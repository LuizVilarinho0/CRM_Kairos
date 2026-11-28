"""Conversas: chat interno (migração 037) com o banco simulado.  Rodar: testar.bat

As regras do banco (quem lê o quê, sessão, limites) também foram testadas num PostgreSQL de verdade; aqui é a API:
rotas, validação e, principalmente, que as leituras automáticas NÃO passam pelo "eu" (não seguram a sessão viva).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_chat as bc  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402
from kairos.rotas import sessao  # noqa: E402

bl.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login):
    token = {"beatriz": "a7" * 32, "helena": "b8" * 32, "admin": "c9" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    c.token = token
    return c


beatriz, helena, admin = cliente("beatriz"), cliente("helena"), cliente("admin")
LE, CA, AD = (banco_falso.USUARIOS[x]["id"] for x in ("beatriz", "helena", "admin"))


def chamadas_eu(fazer):
    sessao._cache_eu.esquecer(beatriz.token)
    antes = banco_falso.CHAMADAS.count("eu")
    r = fazer()
    return r, banco_falso.CHAMADAS.count("eu") - antes


# ---------------------------------------------------------------- leituras não contam como uso
r, eu = chamadas_eu(lambda: beatriz.get("/api/chat/novidades"))
ok(r.status_code == 200 and r.json()["nao_lidas"] == 0 and eu == 0, "novidades: responde sem passar pelo 'eu' (não renova a sessão)")
r, eu = chamadas_eu(lambda: beatriz.get("/api/chat/conversas"))
ok(r.status_code == 200 and r.json()[0]["tipo"] == "equipe" and eu == 0, "lista de conversas: começa com 'Toda a equipe', sem 'eu'")
r, eu = chamadas_eu(lambda: beatriz.get("/api/chat/pessoas"))
ok(r.status_code == 200 and any(p["eu"] and p["id"] == LE for p in r.json()) and eu == 0, "pessoas, sem 'eu'")
equipe = beatriz.get("/api/chat/conversas").json()[0]["id"]
helena.get("/api/chat/novidades")   # as pessoas já estão na equipe (a migração põe todo mundo)
admin.get("/api/chat/novidades")

r, eu = chamadas_eu(lambda: beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "Bom dia!"}, headers=H))
ok(r.status_code == 200 and r.json()["texto"] == "Bom dia!" and eu == 1, "enviar conta como uso (passa pelo 'eu')")
m1 = r.json()

n = helena.get("/api/chat/novidades").json()
ok(n["nao_lidas"] == 1 and n["aviso"]["autor"] == "Beatriz Moura" and n["aviso"]["texto"] == "Bom dia!", "Helena vê 1 não lida e o aviso")
r, eu = chamadas_eu(lambda: beatriz.post(f"/api/chat/conversas/{equipe}/lida", json={"ate": m1["id"]}, headers=H))
ok(r.status_code == 200 and eu == 0, "marcar como lida (automático) não conta como uso")
helena.post(f"/api/chat/conversas/{equipe}/lida", json={"ate": m1["id"]}, headers=H)
ok(helena.get("/api/chat/novidades").json()["nao_lidas"] == 0, "depois de ler, zera")

# ---------------------------------------------------------------- conversa direta e privacidade
d = beatriz.post("/api/chat/direta", json={"usuario_id": CA}, headers=H).json()["id"]
ok(helena.post("/api/chat/direta", json={"usuario_id": LE}, headers=H).json()["id"] == d, "conversa direta: a mesma para os dois")
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Helena, aprova o desconto de 5%?"}, headers=H)
ok(admin.get(f"/api/chat/conversas/{d}/mensagens").status_code == 404, "quem não participa (nem o admin) não lê: 404")
ok(admin.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "oi"}, headers=H).status_code == 400, "nem escreve")
r = helena.get(f"/api/chat/conversas/{d}/mensagens").json()
ok(r["conversa"]["tipo"] == "direta" and r["mensagens"][-1]["texto"].startswith("Helena, aprova") and not r["tem_mais"],
   "a outra pessoa lê a conversa")
ultima = r["mensagens"][-1]["id"]
nv = beatriz.get(f"/api/chat/novidades?conversa={d}&depois={ultima}").json()
ok(nv["aberta"]["mensagens"] == [] and nv["aberta"]["lidas"][0]["usuario_id"] == CA, "novidades da conversa aberta e o 'Visto'")
helena.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Aprovo."}, headers=H)
nv = beatriz.get(f"/api/chat/novidades?conversa={d}&depois={ultima}").json()
ok([m["texto"] for m in nv["aberta"]["mensagens"]] == ["Aprovo."], "chega só a mensagem nova")
desde = nv["agora"]
r = beatriz.post(f"/api/chat/mensagens/{ultima}", json={"texto": "Helena, aprova o desconto de 4%?"}, headers=H)
ok(r.status_code == 200 and r.json()["editada"], "editar a própria mensagem")
nv = helena.get("/api/chat/novidades", params={"conversa": d, "depois": ultima + 5, "desde": desde}).json()
ok([m["id"] for m in nv["aberta"]["alteradas"]] == [ultima], "a edição chega para a outra pessoa")
ok(helena.post(f"/api/chat/mensagens/{ultima}/apagar", headers=H).status_code == 400, "não apaga a mensagem dos outros")
r = beatriz.post(f"/api/chat/mensagens/{ultima}/apagar", headers=H).json()
ok(r["apagada"] and r["texto"] is None, "apagar a própria")

# ---------------------------------------------------------------- grupos
r = beatriz.post("/api/chat/grupos", json={"nome": "  Orçamentos SP ", "membros": [CA]}, headers=H)
g = r.json()["id"]
ok(r.status_code == 200 and helena.get(f"/api/chat/conversas/{g}/mensagens").json()["conversa"]["nome"] == "Orçamentos SP",
   "criar grupo (nome sem espaços nas pontas)")
ok(beatriz.post("/api/chat/grupos", json={"nome": "Vazio", "membros": []}, headers=H).status_code == 400, "grupo sem ninguém: 400")
ok(beatriz.post("/api/chat/grupos", json={"nome": "x" * 61, "membros": [CA]}, headers=H).status_code == 422, "nome comprido: 422")
beatriz.post(f"/api/chat/grupos/{g}", json={"nome": "Orçamentos SP", "membros": [CA, AD]}, headers=H)
r = admin.get(f"/api/chat/conversas/{g}/mensagens")
ok(r.status_code == 200, "adicionar alguém ao grupo")
ok([m["texto"] for m in r.json()["mensagens"]] == ["adicionou Administrador"],
   "quem entra no grupo depois NÃO vê as mensagens de antes (só o aviso de que entrou)")
ok(admin.post(f"/api/chat/grupos/{g}", json={"nome": "Orçamentos SP e MG"}, headers=H).status_code == 200,
   "gestor do grupo pode alterar (o admin é gestor)")
g2 = helena.post("/api/chat/grupos", json={"nome": "Gestão", "membros": [LE]}, headers=H).json()["id"]
ok(beatriz.post(f"/api/chat/grupos/{g2}", json={"nome": "Meu"}, headers=H).status_code == 400,
   "vendedora que não criou o grupo não altera")
ok(admin.post(f"/api/chat/conversas/{g}/silenciar", json={"silenciar": True}, headers=H).status_code == 200, "silenciar")
ok(admin.post(f"/api/chat/conversas/{g}/sair", headers=H).status_code == 200
   and admin.get(f"/api/chat/conversas/{g}/mensagens").status_code == 404, "sair do grupo")
ok(beatriz.post(f"/api/chat/conversas/{equipe}/sair", headers=H).status_code == 400, "não sai de 'Toda a equipe'")

# ---------------------------------------------------------------- validação e segurança
ok(beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": ""}, headers=H).status_code == 422, "mensagem vazia: 422")
ok(beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "x" * 4001}, headers=H).status_code == 422,
   "mais de 4.000 caracteres: 422")
ok(beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "oi", "autor_id": CA}, headers=H).status_code == 422,
   "campo a mais (ex.: autor) é recusado")
ok(beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "oi"}).status_code == 403, "sem o cabeçalho anti-CSRF: 403")
ok(TestClient(app, base_url=URL).get("/api/chat/novidades").status_code == 401, "sem sessão: 401")
banco_falso.SESSOES.pop("d" * 64, None)
fora = TestClient(app, base_url=URL)
fora.cookies.set("kairos_sessao", "e" * 64)
ok(fora.get("/api/chat/novidades").status_code == 401, "sessão que não existe: 401 (a tela volta para o login)")

pr = beatriz.get("/api/chat/novidades?olhando=false").json().get("presenca")
ok(pr and pr["estados"][str(LE)] == "online" and set(pr["estados"].values()) <= {"online", "ausente", "offline"},
   "presença (043): vem junto com as novidades; quem pergunta está online")
# foto do grupo e apelidos (044)
import base64  # noqa: E402
JPG = b"\xff\xd8\xff\xe0" + b"j" * 500
ok(beatriz.post(f"/api/chat/grupos/{g}/foto", json={"foto": base64.b64encode(JPG).decode()}, headers=H).status_code == 200,
   "quem criou o grupo coloca a foto")
r = helena.get(f"/api/chat/conversas/{g}/foto")
ok(r.status_code == 200 and r.content == JPG and r.headers["content-type"] == "image/jpeg", "quem participa vê a foto do grupo")
ok(helena.get("/api/chat/conversas").json() and any(c["id"] == g and c["foto_em"] for c in helena.get("/api/chat/conversas").json()),
   "a lista traz a versão da foto")
ok(admin.get(f"/api/chat/conversas/{g}/foto").status_code == 404, "quem não participa: 404")
ok(beatriz.post(f"/api/chat/grupos/{g}/foto", json={"foto": "R0lGODlh"}, headers=H).status_code == 400, "GIF não: só JPEG/PNG")
ok(beatriz.post("/api/chat/apelidos", json={"usuario_id": CA, "apelido": " Carlinha "}, headers=H).status_code == 200,
   "dar apelido a um colega")
ok(next(p for p in beatriz.get("/api/chat/pessoas").json() if p["id"] == CA)["apelido"] == "Carlinha", "o apelido aparece para quem deu")
ok(next(p for p in admin.get("/api/chat/pessoas").json() if p["id"] == CA)["apelido"] is None, "e só para quem deu")
ok(beatriz.post("/api/chat/apelidos", json={"usuario_id": LE, "apelido": "Eu"}, headers=H).status_code == 400, "apelido para si: 400")
bc.SEM_MIGRACAO["ligada"] = False
r = beatriz.get("/api/chat/novidades")
ok(r.status_code == 200 and r.json()["disponivel"] is False, "servidor sem a migração 037: o menu só não mostra o aviso")
bc.SEM_MIGRACAO["ligada"] = True

print("\nFALHAS:", falhas)
sys.exit(1 if falhas else 0)
