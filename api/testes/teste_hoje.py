"""Home "Minhas tarefas" e busca global (migração 032) com o banco simulado.  Rodar: testar.bat"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_atividades as ba  # noqa: E402
import banco_falso_clientes as bc  # noqa: E402
import banco_falso_fiscal  # noqa: E402,F401  (usuário só do módulo fiscal)
import banco_falso_hoje as bh  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402

bl.instalar(com_exemplos=True)
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login):
    token = {"beatriz": "a7" * 32, "helena": "b8" * 32, "fiscal": "c9" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


beatriz, helena, fiscal = cliente("beatriz"), cliente("helena"), cliente("fiscal")
hoje = date.today()
le = banco_falso.USUARIOS["beatriz"]

# ---------------------------------------------------------------- minhas tarefas
ba.ATIVIDADES.clear()
ba._salvar(le, 555937, None, {"tipo": "tarefa", "titulo": "Atrasada", "prazo": (hoje - timedelta(days=2)).isoformat()})
ba._salvar(le, 679547, None, {"tipo": "tarefa", "titulo": "Hoje", "prazo": hoje.isoformat(), "prioridade": "Alta"})
ba._salvar(le, 555937, None, {"tipo": "tarefa", "titulo": "Daqui a 3 dias", "prazo": (hoje + timedelta(days=3)).isoformat()})
ba._salvar(le, 555937, None, {"tipo": "tarefa", "titulo": "Daqui a 30 dias", "prazo": (hoje + timedelta(days=30)).isoformat()})
ba._salvar(le, 555937, None, {"tipo": "tarefa", "titulo": "Sem prazo"})
fechada = ba._salvar(le, 555937, None, {"tipo": "tarefa", "titulo": "Já feita", "prazo": hoje.isoformat()})
ba.ATIVIDADES[fechada]["situacao"] = "Concluída"
ba._salvar(le, 555937, None, {"tipo": "nota", "titulo": "Nota não é tarefa"})

r = beatriz.get("/api/minhas-tarefas").json()
titulos = [t["titulo"] for t in r["tarefas"]]
ok(r["disponivel"] and titulos == ["Atrasada", "Hoje", "Daqui a 3 dias", "Sem prazo"],
   "tarefas abertas: atrasada, hoje, próximos 7 dias e sem prazo, em ordem (sem as concluídas, notas e as de longe)")
ok(r["tarefas"][0]["atrasada"] and r["tarefas"][1]["hoje"] and r["tarefas"][1]["cliente_nome"], "marca atrasada / de hoje e traz o cliente")
ok(len(beatriz.get("/api/minhas-tarefas?dias=60").json()["tarefas"]) == 5, "mais dias: entra a de 30 dias")
ok(helena.get("/api/minhas-tarefas").json()["tarefas"] == [], "tarefas são de quem é responsável (a gestora não vê as da Beatriz)")
ok(beatriz.get("/api/minhas-tarefas?dias=99").status_code == 422, "dias fora do limite -> 422")

# concluir pela Home (mesma rota da ficha)
tid = r["tarefas"][1]["id"]
ok(beatriz.post(f"/api/clientes/679547/atividades/{tid}", headers=H, json={"situacao": "Concluída"}).status_code == 200,
   "concluir tarefa")
ok("Hoje" not in [t["titulo"] for t in beatriz.get("/api/minhas-tarefas").json()["tarefas"]], "concluída sai da lista")

# retornos agendados por ela
amanha = (hoje + timedelta(days=1)).isoformat()
beatriz.post("/api/clientes/555937/contato", headers=H, json={"canal": "WhatsApp", "resultado": "Interessado", "proximo": amanha})
r = beatriz.get("/api/minhas-tarefas").json()
ok(any(x["tipo"] == "cliente" and x["id"] == 555937 and x["proximo"] == amanha for x in r["retornos"]),
   "retorno agendado pela pessoa aparece")
ok(not any(x["id"] == 555937 for x in helena.get("/api/minhas-tarefas").json()["retornos"]), "retorno de outra pessoa não aparece")

# quem não tem telas de cliente
r = fiscal.get("/api/minhas-tarefas").json()
ok(r["disponivel"] is False and r["tarefas"] == [], "sem telas de cliente: lista indisponível (Home só com atalhos)")

# ---------------------------------------------------------------- busca global
r = beatriz.get("/api/busca?q=brisa").json()
ok([c["codigo"] for c in r["clientes"]] == [555937], "busca por nome")
ok(beatriz.get("/api/busca?q=BRISA").json()["clientes"][0]["codigo"] == 555937, "sem diferença de maiúsculas")
ok(beatriz.get("/api/busca?q=555937").json()["clientes"][0]["codigo"] == 555937, "busca por código")
ok(beatriz.get("/api/busca?q=123.456.789").json()["clientes"][0]["codigo"] == 625871, "busca por CPF com pontuação")
ok(beatriz.get("/api/busca?q=4002").json()["clientes"], "busca por telefone")
ok(any(c["codigo"] == 700101 for c in beatriz.get("/api/busca?q=plasticos").json()["clientes"]),
   "acha oportunidade (cliente sem vendedor) sem acento")
lead = next(x for x in bl.LEADS.values() if x["cnpj"])
r = beatriz.get(f"/api/busca?q={lead['nome'][:6]}").json()
ok(any(x["id"] == lead["id"] for x in r["leads"]), "acha lead pelo nome")
ok(any(x["id"] == lead["id"] for x in beatriz.get(f"/api/busca?q={lead['cnpj'][:8]}").json()["leads"]), "acha lead pelo CNPJ")
ok(beatriz.get("/api/busca?q=a").json() == {"clientes": [], "leads": []}, "menos de 2 letras: nada")
ok(fiscal.get("/api/busca?q=brisa").json() == {"clientes": [], "leads": []}, "sem telas de cliente: não acha cliente")
ok(beatriz.get("/api/busca?q=" + "x" * 101).status_code == 422, "texto longo demais -> 422")
sem = TestClient(app, base_url=URL)
ok(sem.get("/api/busca?q=brisa").status_code == 401 and sem.get("/api/minhas-tarefas").status_code == 401, "sem login -> 401")

# servidor sem a migração 032: nada quebra
bh.SEM_MIGRACAO["ligada"] = False
r = beatriz.get("/api/minhas-tarefas")
ok(r.status_code == 200 and r.json()["disponivel"] is False and "atualizado" in r.json()["aviso"], "sem migração: Home segue com atalhos")
r = beatriz.get("/api/busca?q=brisa")
ok(r.status_code == 200 and r.json()["clientes"] == [] and "aviso" in r.json(), "sem migração: busca avisa")
bh.SEM_MIGRACAO["ligada"] = True
ok(bc.CLIENTES[555937]["nome"], "banco simulado intacto")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
