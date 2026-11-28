"""Oportunidades e Contatos com o banco simulado.  Rodar: testar.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_clientes  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_clientes.instalar()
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


vend = cliente("beatriz", "a" * 64)
gest = cliente("helena", "b" * 64)

r = vend.get("/api/oportunidades")
ok(r.status_code == 200 and len(r.json()["itens"]) == 5, "oportunidades (todas)")
ok(r.json()["contagem"]["minhas"] == 1, "contagem das minhas")
ok(len(vend.get("/api/oportunidades?categoria=industrias").json()["itens"]) == 4, "filtro indústrias")
ok(len(vend.get("/api/oportunidades?situacao=livres").json()["itens"]) == 3, "filtro livres")
ok(vend.get("/api/oportunidades?categoria=hacker").status_code == 422, "categoria inválida -> 422")
ok(len(vend.get("/api/oportunidades", params={"busca": "laticinios"}).json()["itens"]) == 1, "busca")
minha = next(x for x in r.json()["itens"] if x["codigo"] == 700104)
ok(minha["minha"] and minha["prioridade"] >= 0, "marca a oportunidade como minha + prioridade")
ok(vend.post("/api/clientes/700105/liberar", headers=H).status_code == 403, "vendedor não libera marcação -> 403")
ok(vend.post("/api/clientes/700101/passar", headers=H, json={"vendedor_id": 3}).status_code == 403,
   "vendedor não passa cliente -> 403")
ok(gest.post("/api/clientes/700105/liberar", headers=H).status_code == 200, "gestor libera a marcação")
ok(gest.post("/api/clientes/700101/passar", headers=H, json={"vendedor_id": 0}).status_code == 422,
   "vendedor inválido -> 422")
ok(gest.post("/api/clientes/700101/passar", headers=H, json={"vendedor_id": 3}).status_code == 200,
   "gestor passa para a carteira de um vendedor")
ok(len(gest.get("/api/oportunidades").json()["itens"]) == 4, "e ele sai das oportunidades")
c = vend.get("/api/contatos")
ok(c.status_code == 200 and [x["codigo"] for x in c.json()] == [700104], "Contatos: só os que eu marquei")
ok(gest.get("/api/contatos").status_code == 403, "gestor sem a tela Contatos -> 403")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
