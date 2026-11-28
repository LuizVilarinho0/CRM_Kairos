"""Campanhas e Metas com o banco simulado.  Rodar: testar.bat"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_campanhas  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_campanhas.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login, token):
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


vend, gest = cliente("beatriz", "1" * 64), cliente("helena", "2" * 64)
hoje = date.today()
ok(vend.get("/api/campanhas").status_code == 200 and len(vend.get("/api/campanhas").json()) == 1, "lista de campanhas")
d = vend.get("/api/campanhas/1").json()
ok(d["meu_realizado"] == 28100.0 and "valor" not in d["por_vendedor"][1], "vendedor vê só os próprios valores")
ok("valor" in gest.get("/api/campanhas/1").json()["por_vendedor"][1], "gestor vê os valores de todos")
nova = {"nome": "Sensores dezembro", "inicio": hoje.isoformat(), "fim": (hoje + timedelta(days=30)).isoformat(),
        "meta_valor": 50000, "produtos": ["TP-J300"], "categorias": ["geral"]}
ok(vend.post("/api/campanhas", headers=H, json=nova).status_code == 403, "vendedor não cria campanha")
ok(gest.post("/api/campanhas", headers=H, json=nova | {"produtos": []}).status_code == 400, "sem produto -> 400")
ok(gest.post("/api/campanhas", headers=H,
             json=nova | {"fim": (hoje - timedelta(days=1)).isoformat()}).status_code == 400, "fim antes do início -> 400")
ok(gest.post("/api/campanhas", headers=H, json=nova | {"categorias": ["hacker"]}).status_code == 422,
   "categoria inválida -> 422")
r = gest.post("/api/campanhas", headers=H, json=nova)
ok(r.status_code == 200 and r.json()["id"] == 2, "gestor cria campanha")
ok(gest.post("/api/campanhas/2", headers=H, json=nova | {"nome": "Sensores - dezembro"}).status_code == 200, "editar")
ok(gest.post("/api/campanhas/2/cancelar", headers=H).status_code == 200, "cancelar")
ok(len(vend.get("/api/campanhas").json()) == 1, "cancelada some para o vendedor")
ok(len(gest.get("/api/produtos?busca=termopar").json()) == 1, "busca de produtos")
ok("Sensores" in gest.get("/api/produtos/grupos").json(), "linhas de produto")
m = gest.get(f"/api/metas?mes={hoje:%Y-%m}")
ok(m.status_code == 200 and m.json()[0]["meta"] == 60000.0, "metas do mês")
ok(vend.get(f"/api/metas?mes={hoje:%Y-%m}").status_code == 403, "vendedor sem a tela Metas -> 403")
ok(gest.get("/api/metas?mes=2026-1x").status_code == 400, "mês inválido -> 400")
ok(gest.post("/api/metas", headers=H, json={"vendedor_id": 4, "mes": f"{hoje:%Y-%m}", "valor": 70000}).status_code == 200,
   "definir meta")
ok(gest.get(f"/api/metas?mes={hoje:%Y-%m}").json()[1]["meta"] == 70000.0, "meta gravada")
ok(gest.post("/api/metas", headers=H, json={"vendedor_id": 4, "mes": f"{hoje:%Y-%m}", "valor": -5}).status_code == 422,
   "meta negativa -> 422")
ok(gest.post("/api/metas", headers=H, json={"vendedor_id": 4, "mes": f"{hoje:%Y-%m}", "valor": None}).status_code == 200
   and gest.get(f"/api/metas?mes={hoje:%Y-%m}").json()[1]["meta"] is None, "apagar meta")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
