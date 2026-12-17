"""kairos AWH (WhatsApp): público das campanhas e envios/SAIR na ficha, pela chave de integração.  Rodar: testar.bat

As regras do banco (migração 050) estão repetidas em banco_falso_leads.whatsapp_contatos / whatsapp_registrar.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402
from kairos.rotas import integracao  # noqa: E402

bl.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def bot(chave):
    return TestClient(app, base_url=URL, headers={"Authorization": f"Bearer {chave}"} if chave else {})


banco_falso.SESSOES["a" * 64] = {"login": "admin", "pendente": False}
adm = TestClient(app, base_url=URL)
adm.cookies.set("kairos_sessao", "a" * 64)

# ---------------------------------------------------------------- chaves
r = adm.post("/api/admin/integracoes", headers=H, json={"nome": "kairos AWH", "escopos": ["whatsapp"]})
ok(r.status_code == 200 and r.json()["escopos"] == ["whatsapp"], "admin cria chave só com a permissão WhatsApp")
AWH = r.json()["chave"]
OPENBOT = adm.post("/api/admin/integracoes", headers=H, json={"nome": "OpenBot", "escopos": ["leads"]}).json()["chave"]
ok(adm.post("/api/admin/integracoes", headers=H, json={"nome": "X", "escopos": ["tudo"]}).status_code == 422,
   "permissão que não existe -> 422")

# ---------------------------------------------------------------- público (contatos)
ok(bot(None).get("/api/integracao/whatsapp/contatos").status_code == 401, "sem chave -> 401")
r = bot(OPENBOT).get("/api/integracao/whatsapp/contatos")
ok(r.status_code == 403 and "WhatsApp" in r.json()["detail"], "chave sem a permissão WhatsApp -> 403")
ok(not integracao.LIMITE_CHAVE_ERRADA_IP.esgotado("testclient"), "sem permissão não conta como chave errada")

r = bot(AWH).get("/api/integracao/whatsapp/contatos")
itens = r.json()["itens"]
ok(r.status_code == 200 and [x["ref"] for x in itens] == ["pessoa:6", "pessoa:7"],
   "só quem tem WhatsApp e telefone válido (sem a Dora e o Edu)")
ok(itens[0]["telefone"] == "81999991111" and itens[1]["telefone"] == "19988882222", "telefone só com dígitos, sem +55")
ok(r.json()["opcoes"]["vendedores"] == ["BEATRIZ MOURA"], "opções de filtro vêm junto")
r = bot(AWH).get("/api/integracao/whatsapp/contatos", params={"origem": "leads"})
ok([x["ref"] for x in r.json()["itens"]] == ["pessoa:7"], "filtro origem=leads")
ok(bot(AWH).get("/api/integracao/whatsapp/contatos", params={"origem": "fornecedores"}).status_code == 422,
   "origem inválida -> 422")
ok(bot(AWH).get("/api/integracao/whatsapp/contatos", params={"limite": 9000}).status_code == 422, "limite acima de 5000 -> 422")
r = bot(AWH).get("/api/integracao/whatsapp/contatos", params={"limite": 1})
ok(r.json()["tem_mais"] and len(r.json()["itens"]) == 1, "paginação: tem_mais")

# ---------------------------------------------------------------- eventos (envios e SAIR)
URL_EV = "/api/integracao/whatsapp/eventos"
lote = {"eventos": [
    {"id": "awh-1-101", "ref": "pessoa:6", "tipo": "enviado", "campanha": "Black Friday", "em": "2026-11-28T09:00"},
    {"id": "awh-1-102", "ref": "pessoa:7", "tipo": "enviado", "campanha": "Black Friday"},
    {"id": "awh-1-103", "ref": "pessoa:404", "tipo": "enviado"},
]}
ok(bot(OPENBOT).post(URL_EV, json=lote).status_code == 403, "chave sem a permissão não registra -> 403")
r = bot(AWH).post(URL_EV, json=lote)
ok(r.status_code == 200 and r.json()["registrados"] == 2 and r.json()["ignorados"][0]["id"] == "awh-1-103",
   "registra os envios; pessoa que não existe fica de fora")
ok(bl.FICHA_WA[0]["resultado"] == "Mensagem enviada" and bl.FICHA_WA[0]["autor"] == "kairos AWH"
   and "Black Friday" in bl.FICHA_WA[0]["obs"], "na ficha: canal WhatsApp, campanha e o nome da chave como autor")
r = bot(AWH).post(URL_EV, json=lote)
ok(r.json()["registrados"] == 0 and r.json()["repetidos"] == 3 and len(bl.FICHA_WA) == 2, "reenviar o mesmo lote não duplica")

r = bot(AWH).post(URL_EV, json={"eventos": [{"id": "awh-sair-6", "ref": "pessoa:6", "tipo": "descadastro"}]})
ok(r.json()["registrados"] == 1 and bl.FICHA_WA[-1]["resultado"] == "Pediu para não receber", "SAIR vai para a ficha")
r = bot(AWH).get("/api/integracao/whatsapp/contatos")
ok([x["ref"] for x in r.json()["itens"]] == ["pessoa:7"], "quem pediu para sair não volta no público")

for corpo, msg in [
    ({"eventos": []}, "lote vazio"),
    ({"eventos": [{"id": "x", "ref": "cliente:6", "tipo": "enviado"}]}, "ref fora do formato pessoa:<id>"),
    ({"eventos": [{"id": "x", "ref": "pessoa:6", "tipo": "lido"}]}, "tipo que não existe"),
    ({"eventos": [{"id": "x", "ref": "pessoa:6", "tipo": "enviado"}] * 501}, "mais de 500 eventos"),
]:
    ok(bot(AWH).post(URL_EV, json=corpo).status_code == 422, f"{msg} -> 422")
ok(adm.post(URL_EV, headers=H, json=lote).status_code == 401, "cookie da sessão não vale na integração -> 401")

print(f"\n{'TUDO CERTO' if not falhas else f'{falhas} FALHA(S)'}")
sys.exit(1 if falhas else 0)
