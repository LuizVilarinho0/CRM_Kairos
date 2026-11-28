"""Carteira e ficha com o banco simulado.  Rodar: testar.bat"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_clientes  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_clientes.instalar()
TOKEN = "e" * 64
banco_falso.SESSOES[TOKEN] = {"login": "beatriz", "pendente": False}
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


c = TestClient(app, base_url=URL)
c.cookies.set("kairos_sessao", TOKEN)
r = c.get("/api/carteira")
ok(r.status_code == 200 and len(r.json()) == 4, "carteira")
lista = r.json()
ok(lista[0]["prioridade"] >= lista[-1]["prioridade"], "ordenada pela prioridade")
q = next(x for x in lista if x["codigo"] == 555937)
ok(q["marcas"]["retorno"] and any(e["texto"] == "Indústria plástica" for e in q["etiquetas"]),
   "retorno hoje + etiqueta do ramo")
s = next(x for x in lista if x["codigo"] == 512300)
ok(any(e["texto"] == "Risco de crédito" for e in s["etiquetas"]) and any(e["texto"] == "Herdado" for e in s["etiquetas"]),
   "risco de crédito e herdado")
f = c.get("/api/clientes/679547")
ok(f.status_code == 200 and f.json()["cliente"]["marcas"]["receita"], "ficha + sugestão de contato da Receita")
ok(c.get("/api/clientes/999").status_code == 404, "cliente inexistente / fora da carteira -> 404")
ok(c.get("/api/clientes/abc").status_code == 422, "código inválido -> 422")
amanha = (date.today() + timedelta(days=1)).isoformat()
r = c.post("/api/clientes/555937/contato", headers=H,
           json={"canal": "WhatsApp", "resultado": "Interessado", "obs": "Mandei o catálogo", "proximo": amanha})
ok(r.status_code == 200, "registrar contato")
ok(c.get("/api/clientes/555937").json()["historico"][0]["obs"] == "Mandei o catálogo", "contato aparece no histórico")
ok(c.post("/api/clientes/555937/contato", headers=H,
          json={"canal": "Fax", "resultado": "Interessado"}).status_code == 422, "canal inválido -> 422")
ontem = (date.today() - timedelta(days=1)).isoformat()
ok(c.post("/api/clientes/555937/contato", headers=H,
          json={"canal": "Telefone", "resultado": "Interessado", "proximo": ontem}).status_code == 400,
   "retorno no passado -> 400")
ok(c.post("/api/clientes/555937/contato", json={"canal": "Telefone", "resultado": "Interessado"}).status_code == 403,
   "sem cabeçalho anti-CSRF -> 403")
ok(c.post("/api/clientes/679547/usar-receita", headers=H, json={}).status_code == 400, "usar Receita sem marcar -> 400")
r = c.post("/api/clientes/679547/usar-receita", headers=H, json={"email": True, "telefone": True})
ok(r.status_code == 200 and c.get("/api/clientes/679547").json()["cliente"]["email"] == "financeiro@cpfundidos.exemplo",
   "usar o contato da Receita")
sem = TestClient(app, base_url=URL)
ok(sem.get("/api/carteira").status_code == 401 and sem.get("/api/clientes/555937").status_code == 401,
   "sem login -> 401")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
