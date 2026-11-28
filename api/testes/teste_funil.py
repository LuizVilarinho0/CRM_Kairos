"""Funil de vendas (migração 033) com o banco simulado.  Rodar: testar.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_fiscal  # noqa: E402,F401  (usuário sem telas de cliente)
import banco_falso_funil as bfu  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402

bl.instalar(com_exemplos=True)
bfu.NEGOCIOS.clear(); bfu.HIST.clear()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login):
    token = {"beatriz": "e1" * 32, "helena": "f2" * 32, "fiscal": "a3" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


le, gestora, fiscal = cliente("beatriz"), cliente("helena"), cliente("fiscal")

op = le.get("/api/funil/opcoes").json()
ab = [e for e in op["etapas"] if e["tipo"] == "aberta"]
ok(len(ab) == 5 and op["etapas"][-1]["tipo"] == "perdido" and "Preço" in op["motivos_perda"], "opções: etapas e motivos")
ok(fiscal.get("/api/funil/opcoes").status_code == 403, "sem a tela do funil -> 403")

# criar
r = le.post("/api/funil/negocios", headers=H, json={"titulo": "Coleiras extrusora", "cliente_codigo": 555937, "valor": 12500.5,
                                                    "previsao": "2027-01-10", "origem": "Indicação"})
ok(r.status_code == 200, "criar negócio de cliente")
nid = r.json()["id"]
n = le.get(f"/api/funil/negocios/{nid}").json()
ok(n["etapa"] == "Prospecção" and n["valor"] == 12500.5 and n["alvo_nome"].startswith("BRISA") and n["historico"][0]["evento"] == "criado",
   "abrir: 1ª etapa, valor, cliente e histórico")
lead = next(x for x in bl.LEADS.values() if x["cnpj"])
r = le.post("/api/funil/negocios", headers=H, json={"titulo": "Lead OpenBot", "lead_id": lead["id"], "etapa_id": ab[1]["id"]})
ok(r.status_code == 200 and le.get(f"/api/funil/negocios/{r.json()['id']}").json()["etapa"] == "Contato feito", "criar negócio de lead já numa etapa")
lid = r.json()["id"]
ok(le.post("/api/funil/negocios", headers=H, json={"titulo": "x"}).status_code == 422, "sem cliente nem lead -> 422")
ok(le.post("/api/funil/negocios", headers=H, json={"titulo": "x", "cliente_codigo": 555937, "lead_id": lead["id"]}).status_code == 422,
   "cliente e lead juntos -> 422")
ok(le.post("/api/funil/negocios", headers=H, json={"titulo": "", "cliente_codigo": 555937}).status_code == 422, "sem título -> 422")
ok(le.post("/api/funil/negocios", headers=H, json={"titulo": "x", "cliente_codigo": 555937, "valor": -1}).status_code == 422, "valor negativo -> 422")
ok(le.post("/api/funil/negocios", headers=H, json={"titulo": "x", "cliente_codigo": 999}).status_code == 400, "cliente fora da carteira -> 400")
ok(le.post("/api/funil/negocios", json={"titulo": "x", "cliente_codigo": 555937}).status_code == 403, "sem cabeçalho anti-CSRF -> 403")

# mover / editar
r = le.post(f"/api/funil/negocios/{nid}/mover", headers=H, json={"etapa_id": ab[3]["id"]})
ok(r.status_code == 200 and r.json()["etapa"] == "Orçamento" and r.json()["probabilidade"] == 60, "mover para Orçamento")
ganho = next(e for e in op["etapas"] if e["tipo"] == "ganho")
ok(le.post(f"/api/funil/negocios/{nid}/mover", headers=H, json={"etapa_id": ganho["id"]}).status_code == 400, "arrastar para Ganho não vale")
ok(le.post(f"/api/funil/negocios/{nid}", headers=H, json={"valor": 15000, "probabilidade": 75}).status_code == 200, "editar valor e probabilidade")
ok(le.post(f"/api/funil/negocios/{nid}", headers=H, json={}).status_code == 400, "editar sem nada -> 400")
ok(le.post(f"/api/funil/negocios/{nid}", headers=H, json={"cliente_codigo": 1}).status_code == 400, "o cliente não muda depois")

# listar
lst = le.get("/api/funil/negocios").json()
ok({x["id"] for x in lst} == {nid, lid}, "listar abertos")
ok([x["id"] for x in le.get("/api/funil/negocios?busca=coleiras").json()] == [nid], "listar com busca")
ok([x["id"] for x in le.get(f"/api/funil/negocios?situacao=todos&lead_id={lead['id']}").json()] == [lid], "negócios do lead (ficha)")
ok([x["id"] for x in le.get("/api/funil/negocios?situacao=todos&cliente_codigo=555937").json()] == [nid], "negócios do cliente (ficha)")

# fechar
ok(le.post(f"/api/funil/negocios/{nid}/fechar", headers=H, json={"resultado": "perdido"}).status_code == 400, "perder sem motivo -> 400")
ok(le.post(f"/api/funil/negocios/{nid}/fechar", headers=H, json={"resultado": "perdido", "motivo": "Outro"}).status_code == 400,
   "motivo Outro sem explicação -> 400")
r = le.post(f"/api/funil/negocios/{nid}/fechar", headers=H, json={"resultado": "perdido", "motivo": "Preço", "obs": "15% mais barato"})
ok(r.status_code == 200 and r.json()["situacao"] == "perdido" and r.json()["motivo_perda"] == "Preço", "perder com motivo")
ok([x["id"] for x in le.get("/api/funil/negocios?situacao=perdido").json()] == [nid], "aparece nos perdidos")
ok(le.post(f"/api/funil/negocios/{nid}/mover", headers=H, json={"etapa_id": ab[0]["id"]}).status_code == 400, "fechado não muda de etapa")
r = le.post(f"/api/funil/negocios/{nid}/reabrir", headers=H, json={})
ok(r.status_code == 200 and r.json()["situacao"] == "aberto" and r.json()["motivo_perda"] is None, "reabrir")
r = le.post(f"/api/funil/negocios/{nid}/fechar", headers=H, json={"resultado": "ganho"})
ok(r.status_code == 200 and r.json()["etapa"] == "Ganho", "ganhar")

# visibilidade
ok({x["id"] for x in gestora.get("/api/funil/negocios?situacao=todos").json()} == {nid, lid}, "gestora vê todos")
ok(gestora.get("/api/funil/opcoes").json()["gestor"], "gestora: opções de gestor")
ok(le.post(f"/api/funil/negocios/{lid}", headers=H, json={"dono_id": 5}).status_code == 400, "vendedora não passa negócio")
ok(gestora.post(f"/api/funil/negocios/{lid}", headers=H, json={"dono_id": 5}).status_code == 200, "gestora passa o negócio")
ok(le.get(f"/api/funil/negocios/{lid}").status_code == 404, "depois de passado, a vendedora não abre mais")

# etapas (gestor)
novas = [{"id": e["id"], "nome": e["nome"], "probabilidade": e["probabilidade"]} for e in ab]
novas[0]["nome"] = "Primeiro contato"
novas.insert(2, {"nome": "Visita técnica", "probabilidade": 30})
r = gestora.post("/api/funil/etapas", headers=H, json={"etapas": novas})
ok(r.status_code == 200 and [e["nome"] for e in r.json() if e["tipo"] == "aberta"][:3] == ["Primeiro contato", "Contato feito", "Visita técnica"],
   "gestora renomeia e inclui etapa")
ok(le.post("/api/funil/etapas", headers=H, json={"etapas": novas}).status_code == 400, "vendedora não muda etapas")
ok(gestora.post("/api/funil/etapas", headers=H, json={"etapas": []}).status_code == 422, "sem etapas -> 422")

# excluir
r = le.post("/api/funil/negocios", headers=H, json={"titulo": "Teste", "cliente_codigo": 512300})
x = r.json()["id"]
ok(le.post(f"/api/funil/negocios/{x}/excluir", headers=H).status_code == 200 and le.get(f"/api/funil/negocios/{x}").status_code == 404,
   "quem criou exclui")
sem = TestClient(app, base_url=URL)
ok(sem.get("/api/funil/negocios").status_code == 401, "sem login -> 401")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
